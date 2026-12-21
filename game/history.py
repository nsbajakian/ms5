"""The history of played games: the single source of truth for statistics.

Every game that is counted becomes a ``GameRecord``. Statistics, best
times, streaks, goals and charts are all derived from the records, so a
new view of the data never needs new bookkeeping while playing.

A record is *full* (the board and the timed moves are present) or
*pruned* (only the summary, times and results remain). Everything
derived works from a pruned record, which is why ``summary`` holds the
per-game metrics.

Storage is a ``history`` directory with an append-only ``current.jsonl``
and closed segments ``0001.jsonl.xz``, ``0002.jsonl.xz`` and so on. When
the active file reaches ``ROLL_SIZE`` records it is compressed into the
next segment, and old records lose their board and moves, except the
newest ``KEEP_FULL`` and those that hold a personal best.
"""

from __future__ import annotations

import json
import lzma
import re
import uuid
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, fields, replace
from enum import StrEnum
from itertools import pairwise
from pathlib import Path
from typing import Any

from analysis import ProofMetrics, efficiency, minimum_clicks
from board import Board, Grid
from generator import Level
from solver import Tier

from .assists import AssistKind
from .files import write_atomic
from .moves import (
    MARK_KINDS,
    Move,
    MoveKind,
    move_from_json,
    move_to_json,
    opened_cells,
)

HISTORY_VERSION = 1
ROLL_SIZE = 500
KEEP_FULL = 2000
CURRENT = "current.jsonl"
SEGMENT = re.compile(r"\d{4}\.jsonl\.xz")
# Summary fields that older records lack; they are read as unknown.
PROOF_FIELDS = ("steps_t0", "steps_t1", "steps_t2", "steps_t3", "proof_depth")
LATER_FIELDS = frozenset({"min_clicks", "efficiency", *PROOF_FIELDS})
# Fields that hold a whole number or None (unknown).
_COUNT_OR_NONE = frozenset({"min_clicks", *PROOF_FIELDS})


class Outcome(StrEnum):
    """How a recorded game ended."""

    WON = "won"
    LOST = "lost"
    ABANDONED = "abandoned"


class ModeKind(StrEnum):
    """What kind of game was played.

    Only ``LEVEL`` games count in the statistics; drills, ladder rungs,
    custom boards from the editor, level games played without chording
    (``NOCHORD``, named after the level) and levels on hex boards
    (``HEX``, named after the level) are stored, and left out of them.
    """

    LEVEL = "level"
    DRILL = "drill"
    RUNG = "rung"
    CUSTOM = "custom"
    NOCHORD = "nochord"
    HEX = "hex"


@dataclass(frozen=True, slots=True)
class Mode:
    """The kind of a game and its name within that kind."""

    kind: ModeKind
    name: str

    @classmethod
    def of_level(cls, level: Level) -> Mode:
        """Return the mode of a preset-level game.

        Args:
            level: The level played.

        Returns:
            The mode, named after the level.
        """
        return cls(ModeKind.LEVEL, level.value)

    @classmethod
    def without_chords(cls, level: Level) -> Mode:
        """Return the mode of a preset-level game played without chording.

        Args:
            level: The level played.

        Returns:
            The ``nochord`` mode, named after the level.
        """
        return cls(ModeKind.NOCHORD, level.value)

    @classmethod
    def of_hex(cls, level: Level) -> Mode:
        """Return the mode of a preset level played on a hex board.

        Args:
            level: The level played.

        Returns:
            The ``hex`` mode, named after the level.
        """
        return cls(ModeKind.HEX, level.value)

    @property
    def level(self) -> Level | None:
        """Return the preset level a level mode plays, on any board.

        Returns:
            The level of a ``level``, ``nochord`` or ``hex`` mode; None
            for any other.
        """
        if self.kind in (ModeKind.LEVEL, ModeKind.NOCHORD, ModeKind.HEX):
            return Level(self.name)
        return None

    @property
    def key(self) -> str:
        """Return a string that identifies the mode.

        Returns:
            ``kind:name``.
        """
        return f"{self.kind.value}:{self.name}"


@dataclass(frozen=True, slots=True)
class BoardRecord:
    """The board of a full record; ``hex`` for a board of hexagons."""

    width: int
    height: int
    mines: tuple[int, ...]
    first_click: int
    hex: bool = False

    @property
    def grid(self) -> Grid:
        """Return the board's geometry.

        Returns:
            The grid, square or hex.
        """
        return Grid(self.width, self.height, self.hex)


@dataclass(frozen=True, slots=True)
class Summary:
    """Per-game metrics, worked out once when the game is recorded.

    Efficiency:
        ``clicks`` (reveals and chords), ``opened`` (cells open at the
        end), ``clicks_per_cell`` and ``wasted_clicks``: clicks that
        opened nothing and did not hit a mine, plus flag clicks that
        were reverted later (the flag and its removal each count).
        A chord that has nothing to open is not a move, so it is not
        counted. ``min_clicks`` is the fewest clicks that open every safe
        cell of the board, and ``efficiency`` that minimum over
        ``clicks`` for a won game (above 1 when chords saved clicks).
        Both are None when unknown, as in records from before they
        existed.

    Board, for the expected time (``game.expected``):
        ``steps_t0`` to ``steps_t3``, the proof's steps per tier, and
        ``proof_depth``, its longest chain of steps; None when unknown.

    Pace, in seconds on the game clock:
        ``first_move_seconds`` from the opening click to the next move,
        ``longest_pause`` and ``mean_gap`` between moves.

    Accuracy:
        ``flags_placed`` clicks, ``flags_final`` flags standing at the
        end, ``flags_correct`` of those on mines, ``flag_precision``,
        ``undos`` and whether the game was ``lost``.
    """

    moves: int = 0
    clicks: int = 0
    opened: int = 0
    clicks_per_cell: float | None = None
    wasted_clicks: int = 0
    first_move_seconds: float | None = None
    longest_pause: float | None = None
    mean_gap: float | None = None
    flags_placed: int = 0
    flags_final: int = 0
    flags_correct: int = 0
    flag_precision: float | None = None
    undos: int = 0
    lost: bool = False
    min_clicks: int | None = None
    efficiency: float | None = None
    steps_t0: int | None = None
    steps_t1: int | None = None
    steps_t2: int | None = None
    steps_t3: int | None = None
    proof_depth: int | None = None

    @classmethod
    def from_json(cls, data: Any) -> Summary:
        """Decode a summary.

        Args:
            data: Mapping written by ``asdict``.

        Returns:
            The summary.

        Raises:
            ValueError: A field is missing, unknown or has the wrong type.
        """
        defaults = {f.name: f.default for f in fields(cls)}
        if not isinstance(data, dict) or not (
            set(defaults) - LATER_FIELDS <= set(data) <= set(defaults)
        ):
            raise ValueError("A summary must have exactly the summary fields")
        for name, value in data.items():
            default = defaults[name]
            if isinstance(default, bool):
                valid = isinstance(value, bool)
            elif isinstance(default, int):
                valid = type(value) is int and value >= 0
            elif name in _COUNT_OR_NONE:
                valid = value is None or (type(value) is int and value >= 0)
            else:
                valid = value is None or (
                    isinstance(value, int | float) and not isinstance(value, bool)
                )
            if not valid:
                raise ValueError(f"Summary field {name} has the wrong type")
        return cls(**data)


def summarize(
    moves: Sequence[Move],
    mines: Iterable[int],
    outcome: Outcome,
    min_clicks: int | None = None,
    proof: ProofMetrics | None = None,
) -> Summary:
    """Work out the metrics of a game.

    Args:
        moves: The game's timed moves.
        mines: Mine cells.
        outcome: How the game ended.
        min_clicks: The board's minimum number of clicks, if known.
        proof: The metrics of the board's proof, if known.

    Returns:
        The summary.
    """
    mine_set = set(mines)
    # Safe marks are the player's private notes: they change no metric.
    moves = [m for m in moves if m.kind not in MARK_KINDS]
    clicks = [m for m in moves if m.kind in (MoveKind.REVEAL, MoveKind.CHORD)]
    empty = sum(1 for m in clicks if not m.opened and m.exploded is None)
    opened = len(opened_cells(moves))
    flags: set[int] = set()
    placed = reverted = 0
    for move in moves:
        if move.kind is MoveKind.FLAG:
            flags.add(move.cell)
            placed += 1
        elif move.kind is MoveKind.UNFLAG:
            flags.discard(move.cell)
            reverted += 1
    correct = len(flags & mine_set)
    times = [m.at for m in moves]
    gaps = [b - a for a, b in pairwise(times)]
    ratio = None
    if outcome is Outcome.WON and min_clicks is not None:
        ratio = efficiency(min_clicks, len(clicks))
    return Summary(
        moves=len(moves),
        clicks=len(clicks),
        opened=opened,
        clicks_per_cell=len(clicks) / opened if opened else None,
        wasted_clicks=empty + 2 * reverted,
        first_move_seconds=_first_move(moves),
        longest_pause=max(gaps, default=None),
        mean_gap=sum(gaps) / len(gaps) if gaps else None,
        flags_placed=placed,
        flags_final=len(flags),
        flags_correct=correct,
        flag_precision=correct / len(flags) if flags else None,
        undos=sum(1 for m in moves if m.kind is MoveKind.UNDO),
        lost=outcome is Outcome.LOST,
        min_clicks=min_clicks,
        efficiency=ratio,
        **_proof_fields(proof),
    )


def describe_efficiency(summary: Summary) -> str:
    """Write the minimum clicks and the efficiency of a game.

    Args:
        summary: The game's summary.

    Returns:
        For example ``"min 38 clicks, 82%"``; empty when either is unknown.
    """
    if summary.min_clicks is None or summary.efficiency is None:
        return ""
    return f"min {summary.min_clicks} clicks, {summary.efficiency:.0%}"


def _proof_fields(proof: ProofMetrics | None) -> dict[str, int | None]:
    # The proof's steps per tier and its depth, all unknown without it.
    if proof is None:
        return dict.fromkeys(PROOF_FIELDS)
    tiers = [proof.steps_by_tier.get(tier, 0) for tier in Tier]
    return dict(zip(PROOF_FIELDS, [*tiers, proof.proof_depth], strict=True))


def _first_move(moves: Sequence[Move]) -> float | None:
    opening = next(
        (
            i
            for i, m in enumerate(moves)
            if m.kind not in (MoveKind.FLAG, MoveKind.UNFLAG)
        ),
        None,
    )
    if opening is None or opening + 1 >= len(moves):
        return None
    return moves[opening + 1].at - moves[opening].at


@dataclass(frozen=True, slots=True)
class GameRecord:
    """One game, as kept in the history.

    ``seconds`` is the time played on the game clock, whatever the
    outcome. ``assists`` lists what the game used (``LOADED`` included).
    ``board`` and ``moves`` are both present (a full record) or both
    None (a pruned one). ``analysis`` is for results worked out later,
    such as per-rule replay results; the history never reads it.
    ``misclick`` marks a loss the player said was a slip of the hand:
    its losing move is not judged (see ``judged_moves``).
    """

    id: str
    started: float
    ended: float
    mode: Mode
    level: Level | None
    outcome: Outcome
    seconds: float
    assists: tuple[AssistKind, ...]
    board: BoardRecord | None
    moves: tuple[Move, ...] | None
    summary: Summary
    analysis: Mapping[str, Any] | None = None
    misclick: bool = False

    def __post_init__(self) -> None:
        """Check the record is full or pruned.

        Raises:
            ValueError: Only one of ``board`` and ``moves`` is present, or
                a level record has no level.
        """
        if (self.board is None) != (self.moves is None):
            raise ValueError("A record needs its board and moves, or neither")
        if (self.mode.kind is ModeKind.LEVEL) != (self.level is not None):
            raise ValueError("Exactly the level records name a level")

    @classmethod
    def new(
        cls,
        *,
        mode: Mode,
        level: Level | None,
        outcome: Outcome,
        seconds: float,
        assists: Iterable[AssistKind],
        ended: float,
        board: BoardRecord | None,
        moves: Sequence[Move] | None,
        misclick: bool = False,
        proof: ProofMetrics | None = None,
    ) -> GameRecord:
        """Create a record for a game that just ended.

        Args:
            mode: The kind of game.
            level: Its preset level, if it has one.
            outcome: How it ended.
            seconds: Time played.
            assists: Assists used.
            ended: Wall-clock end time (epoch seconds).
            board: The board, or None for a pruned record.
            moves: The timed moves, or None for a pruned record.
            misclick: The player said the losing move was a misclick;
                only a loss keeps it.
            proof: The metrics of the board's proof, kept in the summary
                for the expected time.

        Returns:
            The record, with a new id and its summary.
        """
        mines = () if board is None else board.mines
        minimum = None
        if board is not None:
            grid = board.grid
            minimum = minimum_clicks(Board(grid, frozenset(board.mines)))
        return cls(
            id=uuid.uuid4().hex,
            started=ended - seconds,
            ended=ended,
            mode=mode,
            level=level,
            outcome=outcome,
            seconds=seconds,
            assists=tuple(sorted(set(assists))),
            board=board,
            moves=None if moves is None else tuple(moves),
            summary=Summary()
            if moves is None
            else summarize(moves, mines, outcome, minimum, proof),
            misclick=misclick and outcome is Outcome.LOST,
        )

    @property
    def assisted(self) -> bool:
        """Report whether the game counts as assisted.

        Returns:
            True when any assist was used.
        """
        return bool(self.assists)

    @property
    def judged_moves(self) -> tuple[Move, ...] | None:
        """Return the moves a replay judges as the player's reasoning.

        Returns:
            The moves, without the losing one when it was a misclick;
            None for a pruned record.
        """
        if self.moves is None or not self.misclick:
            return self.moves
        return self.moves[:-1]

    @property
    def full(self) -> bool:
        """Report whether the board and moves are kept.

        Returns:
            False for a pruned record.
        """
        return self.board is not None

    def pruned(self) -> GameRecord:
        """Return the record without its board and moves.

        Returns:
            A pruned copy; the summary and analysis stay.
        """
        return replace(self, board=None, moves=None)

    def to_json(self) -> dict[str, Any]:
        """Encode for storage.

        Returns:
            JSON-ready mapping with a format version.
        """
        board = None
        if self.board is not None:
            board = {
                "width": self.board.width,
                "height": self.board.height,
                "mines": list(self.board.mines),
                "first_click": self.board.first_click,
            }
            # Written only for hex boards, so square records keep their form.
            if self.board.hex:
                board["hex"] = True
        return {
            "version": HISTORY_VERSION,
            "id": self.id,
            "started": self.started,
            "ended": self.ended,
            "mode": {"kind": self.mode.kind.value, "name": self.mode.name},
            "level": None if self.level is None else self.level.value,
            "outcome": self.outcome.value,
            "seconds": self.seconds,
            "assists": [a.value for a in self.assists],
            "board": board,
            "moves": None
            if self.moves is None
            else [move_to_json(m) for m in self.moves],
            "summary": asdict(self.summary),
            "analysis": self.analysis,
        } | ({"misclick": True} if self.misclick else {})

    @classmethod
    def from_json(cls, data: Any) -> GameRecord:
        """Decode a stored record.

        Args:
            data: Decoded JSON.

        Returns:
            The record.

        Raises:
            ValueError: The data is not a supported record.
        """
        try:
            return cls._decode(data)
        except (KeyError, TypeError) as error:
            raise ValueError(f"Malformed record: {error!r}") from error

    @classmethod
    def _decode(cls, data: Any) -> GameRecord:
        if not isinstance(data, dict) or data["version"] != HISTORY_VERSION:
            raise ValueError("Unsupported history record")
        board = moves = None
        if (data["board"] is None) != (data["moves"] is None):
            raise ValueError("A record needs its board and moves, or neither")
        if data["board"] is not None:
            b = data["board"]
            hex_board = b.get("hex", False)
            if type(hex_board) is not bool:
                raise ValueError("A record's hex must be true or false")
            board = BoardRecord(
                b["width"], b["height"], tuple(b["mines"]), b["first_click"], hex_board
            )
            size = board.width * board.height
            if any(type(c) is not int or not 0 <= c < size for c in board.mines):
                raise ValueError("A record's mines are outside its board")
            moves = tuple(move_from_json(m, size) for m in data["moves"])
        level = data["level"]
        analysis = data["analysis"]
        if analysis is not None and not isinstance(analysis, dict):
            raise ValueError("analysis must be a mapping or null")
        misclick = data.get("misclick", False)
        if type(misclick) is not bool:
            raise ValueError("A record's misclick must be true or false")
        times = (data["started"], data["ended"], data["seconds"])
        if any(type(t) not in (int, float) for t in times):
            raise ValueError("A record's times must be numbers")
        return cls(
            id=str(data["id"]),
            started=float(data["started"]),
            ended=float(data["ended"]),
            mode=Mode(ModeKind(data["mode"]["kind"]), str(data["mode"]["name"])),
            level=None if level is None else Level(level),
            outcome=Outcome(data["outcome"]),
            seconds=float(data["seconds"]),
            assists=tuple(AssistKind(a) for a in data["assists"]),
            board=board,
            moves=moves,
            summary=Summary.from_json(data["summary"]),
            analysis=analysis,
            misclick=misclick,
        )


def history_dir(stats_path: Path) -> Path:
    """Return the history directory that belongs to a statistics file.

    Args:
        stats_path: The statistics file.

    Returns:
        ``history`` next to it.
    """
    return stats_path.parent / "history"


def best_holders(records: Iterable[GameRecord]) -> set[str]:
    """Find the records that hold a personal best.

    The best is the fastest unassisted win in a mode (the earliest one
    on a tie), the same rule as the best time in the statistics.

    Args:
        records: Records, oldest first.

    Returns:
        Their ids.
    """
    best: dict[str, GameRecord] = {}
    for record in records:
        if record.outcome is not Outcome.WON or record.assisted:
            continue
        held = best.get(record.mode.key)
        if held is None or record.seconds < held.seconds:
            best[record.mode.key] = record
    return {record.id for record in best.values()}


def mean_efficiencies(records: Iterable[GameRecord]) -> dict[str, float]:
    """Average the efficiency of the unassisted wins in each mode.

    Args:
        records: Records in any order.

    Returns:
        Mean efficiency by mode key; a mode with no known value is left
        out.
    """
    found: dict[str, list[float]] = {}
    for record in records:
        value = record.summary.efficiency
        if record.outcome is Outcome.WON and not record.assisted and value is not None:
            found.setdefault(record.mode.key, []).append(value)
    return {key: sum(values) / len(values) for key, values in found.items()}


def _parse(text: str) -> Iterator[GameRecord]:
    # A line that does not decode (a write cut short) is skipped.
    for line in text.splitlines():
        try:
            yield GameRecord.from_json(json.loads(line))
        except ValueError:
            continue


def _encode(records: Iterable[GameRecord]) -> bytes:
    return "".join(json.dumps(r.to_json()) + "\n" for r in records).encode("utf-8")


class HistoryStore:
    """The history directory: an active file and compressed segments.

    ``roll_size`` and ``keep`` are parameters so tests can use small
    numbers.
    """

    def __init__(
        self, directory: Path, roll_size: int = ROLL_SIZE, keep: int = KEEP_FULL
    ) -> None:
        """Open a history; nothing is read or created yet.

        Args:
            directory: Where the files live.
            roll_size: Records in the active file before it is rolled.
            keep: Newest records that keep their board and moves.
        """
        self.directory = directory
        self.roll_size = roll_size
        self.keep = keep
        self._active: tuple[int, str] | None = None

    @property
    def current_path(self) -> Path:
        """Return the active file.

        Returns:
            Path of ``current.jsonl``.
        """
        return self.directory / CURRENT

    def segments(self) -> list[Path]:
        """List the closed segments.

        Returns:
            Paths, oldest first.
        """
        if not self.directory.is_dir():
            return []
        return sorted(p for p in self.directory.iterdir() if SEGMENT.fullmatch(p.name))

    def records(self) -> Iterator[GameRecord]:
        """Read every record.

        A segment that cannot be read is skipped, and so is a record
        that is cut short. A record that appears twice (a roll that was
        interrupted) is returned once.

        Yields:
            Records, oldest first.
        """
        seen: set[str] = set()
        for path in self.segments():
            for record in self._read_segment(path):
                if record.id not in seen:
                    seen.add(record.id)
                    yield record
        for record in self._read_current():
            if record.id not in seen:
                seen.add(record.id)
                yield record

    def stamp(self) -> str:
        """Return a short string that changes whenever a record is added.

        Used to tell whether a cache built from the history is stale.

        Returns:
            Segment count, active record count and last active id.
        """
        count, last = self._state()
        return f"{len(self.segments())}:{count}:{last}"

    def append(self, record: GameRecord) -> None:
        """Add a record, rolling the active file when it is full.

        Args:
            record: The record to add.

        Raises:
            OSError: The record could not be written.
        """
        count, _ = self._state()
        line = json.dumps(record.to_json()) + "\n"
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.current_path.open("ab") as handle:
            # A write that was cut short leaves no newline; start afresh.
            if handle.tell() and self._ends_unfinished():
                handle.write(b"\n")
            handle.write(line.encode("utf-8"))
        self._active = (count + 1, record.id)
        if count + 1 >= self.roll_size:
            self.roll()

    def roll(self) -> None:
        """Compress the active file into the next segment, then prune.

        Raises:
            OSError: A file could not be written.
        """
        records = list(self._read_current())
        if records:
            number = int(self.segments()[-1].name[:4]) + 1 if self.segments() else 1
            path = self.directory / f"{number:04d}.jsonl.xz"
            write_atomic(path, lzma.compress(_encode(records)))
        self.current_path.unlink(missing_ok=True)
        self._active = None
        self.prune()

    def prune(self) -> None:
        """Strip old records to their summaries.

        The newest ``keep`` records and every record that holds a
        personal best keep their board and moves. Only the closed
        segments are rewritten.

        Raises:
            OSError: A segment could not be rewritten.
        """
        everything = list(self.records())
        keep = {r.id for r in everything[max(len(everything) - self.keep, 0) :]}
        keep |= best_holders(everything)
        for path in self.segments():
            records = list(self._read_segment(path))
            kept = [r if r.id in keep else r.pruned() for r in records]
            if kept != records:
                write_atomic(path, lzma.compress(_encode(kept)))

    def set_analysis(self, record_id: str, analysis: Mapping[str, Any]) -> bool:
        """Store results worked out after a record was added.

        The file that holds the record (the active file, or else the
        newest segment that has it) is rewritten with the record's
        ``analysis`` replaced. The stamp does not change: the statistics
        never read the analysis.

        Args:
            record_id: The record's id.
            analysis: JSON-ready results.

        Returns:
            False when no file holds the record.

        Raises:
            OSError: The file could not be rewritten.
        """
        records = list(self._read_current())
        if self._replace_analysis(records, record_id, analysis):
            write_atomic(self.current_path, _encode(records))
            return True
        for path in reversed(self.segments()):
            records = list(self._read_segment(path))
            if self._replace_analysis(records, record_id, analysis):
                write_atomic(path, lzma.compress(_encode(records)))
                return True
        return False

    @staticmethod
    def _replace_analysis(
        records: list[GameRecord], record_id: str, analysis: Mapping[str, Any]
    ) -> bool:
        for index, record in enumerate(records):
            if record.id == record_id:
                records[index] = replace(record, analysis=dict(analysis))
                return True
        return False

    def clear(self) -> None:
        """Delete the whole history.

        Raises:
            OSError: A file could not be deleted.
        """
        for path in [*self.segments(), self.current_path]:
            path.unlink(missing_ok=True)
        self._active = None

    def _state(self) -> tuple[int, str]:
        if self._active is None:
            records = list(self._read_current())
            self._active = (len(records), records[-1].id if records else "")
        return self._active

    def _ends_unfinished(self) -> bool:
        with self.current_path.open("rb") as handle:
            handle.seek(-1, 2)
            return handle.read(1) != b"\n"

    def _read_current(self) -> Iterator[GameRecord]:
        try:
            text = self.current_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        yield from _parse(text)

    @staticmethod
    def _read_segment(path: Path) -> Iterator[GameRecord]:
        try:
            text = lzma.decompress(path.read_bytes()).decode("utf-8")
        except OSError, lzma.LZMAError, EOFError, ValueError:
            return
        yield from _parse(text)
