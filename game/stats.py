"""Per-level statistics and best times, derived from the game history.

The history (``game.history``) is the single source of truth.
``stats.json`` is only a cache of the fold below, with the history's
stamp; it is rebuilt from the history when it is missing, unreadable or
stale. Only games of mode ``level`` are folded in: drills and ladder
rungs are kept in the history but never touch these numbers.

Rules:

- A game counts once, when it ends: won or lost.
- A game replaced by a new one (New Game, a level change or loading a
  save) after at least one cell was opened counts as *abandoned*. It is
  played and not won, and it ends the win streak. A game left by quitting
  the app is autosaved (``game.autosave``): it counts only once it ends
  after being resumed, or as abandoned when resuming is declined.
- A game is *assisted* when it was loaded from a save, or when any Assist
  feature was used during play: hint, auto step, auto play, the
  probability overlay or the proof (list or graph). Assisted games are
  counted only in their own two columns (played, won). They never change
  the main counts, the win streak, best times or recent times, so records
  always mean unaided play.
- Undoing a losing move changes nothing already counted: the loss stands,
  and however the retried game ends it is not counted again.
- Custom boards (sizes that match no preset) are not recorded.
- Level games played without chording are recorded under their own
  mode (``nochord:<level>``), outside these numbers, like drills.
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import suppress
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from analysis import ProofMetrics
from generator import Level

from .assists import AssistKind
from .bests import BestBook, BestComparison
from .files import write_atomic
from .game import Game, GameStatus
from .history import (
    BoardRecord,
    GameRecord,
    HistoryStore,
    Mode,
    ModeKind,
    Outcome,
    history_dir,
)
from .mode_records import RecordBook
from .moves import Move
from .training import Climb, Ladder

STATS_VERSION = 2
RECENT_LIMIT = 10
ENV_VAR = "MS5_STATS"
APP_DIR = "ms5"


@dataclass(slots=True)
class LevelStats:
    """Counters for one level."""

    played: int = 0
    won: int = 0
    lost: int = 0
    abandoned: int = 0
    current_streak: int = 0
    best_streak: int = 0
    best_time: float | None = None
    recent_times: list[float] = field(default_factory=list)
    assisted_played: int = 0
    assisted_won: int = 0

    @property
    def win_rate(self) -> float | None:
        """Return the share of unassisted games won.

        Returns:
            Won divided by played, or None before any game.
        """
        return self.won / self.played if self.played else None

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> LevelStats:
        """Build from decoded JSON.

        Args:
            data: Mapping written by ``asdict``.

        Returns:
            Level statistics.

        Raises:
            ValueError: A field is missing or has the wrong type.
        """
        counts = {
            name: data[name]
            for name in (
                "played",
                "won",
                "lost",
                "abandoned",
                "current_streak",
                "best_streak",
                "assisted_played",
                "assisted_won",
            )
        }
        if any(type(v) is not int or v < 0 for v in counts.values()):
            raise ValueError("Counts must be non-negative integers")
        best = data["best_time"]
        if best is not None and not isinstance(best, int | float):
            raise ValueError("best_time must be a number or null")
        recent = data["recent_times"]
        if not isinstance(recent, list) or not all(
            isinstance(t, int | float) for t in recent
        ):
            raise ValueError("recent_times must be a list of numbers")
        return cls(
            **counts,
            best_time=None if best is None else float(best),
            recent_times=[float(t) for t in recent][-RECENT_LIMIT:],
        )


@dataclass(frozen=True, slots=True)
class Recorded:
    """What one recorded game changed.

    ``level`` is None for drills and ladder rungs, which only the history
    keeps; their ``new_best`` comes from their own bests.
    """

    mode: Mode
    level: Level | None
    outcome: Outcome
    assisted: bool
    seconds: float | None
    new_best: bool


@dataclass(slots=True)
class Stats:
    """Statistics for every level."""

    levels: dict[Level, LevelStats] = field(default_factory=dict)
    stamp: str = ""

    @classmethod
    def from_records(cls, records: Iterable[GameRecord]) -> Stats:
        """Fold history records into statistics.

        Args:
            records: Records, oldest first; only level games count.

        Returns:
            The statistics (without a stamp).
        """
        stats = cls()
        for record in records:
            if record.mode.kind is ModeKind.LEVEL and record.level is not None:
                stats.record(
                    record.level,
                    record.outcome,
                    record.seconds if record.outcome is Outcome.WON else None,
                    record.assisted,
                )
        return stats

    def level(self, level: Level) -> LevelStats:
        """Return a level's statistics, creating empty ones if needed.

        Args:
            level: Difficulty level.

        Returns:
            The level's (mutable) statistics.
        """
        return self.levels.setdefault(level, LevelStats())

    def record(
        self, level: Level, outcome: Outcome, seconds: float | None, assisted: bool
    ) -> Recorded:
        """Count one finished or abandoned game.

        Args:
            level: The game's level.
            outcome: How it ended.
            seconds: Time played, for won games.
            assisted: Whether an assist was used (see the module rules).

        Returns:
            What changed, including whether a best time was set.
        """
        entry = self.level(level)
        if assisted:
            entry.assisted_played += 1
            entry.assisted_won += outcome is Outcome.WON
            return Recorded(Mode.of_level(level), level, outcome, True, seconds, False)
        entry.played += 1
        new_best = False
        if outcome is Outcome.WON:
            entry.won += 1
            entry.current_streak += 1
            entry.best_streak = max(entry.best_streak, entry.current_streak)
            if seconds is not None:
                entry.recent_times = [*entry.recent_times, seconds][-RECENT_LIMIT:]
                new_best = entry.best_time is None or seconds < entry.best_time
                if new_best:
                    entry.best_time = seconds
        else:
            entry.current_streak = 0
            if outcome is Outcome.LOST:
                entry.lost += 1
            else:
                entry.abandoned += 1
        return Recorded(Mode.of_level(level), level, outcome, False, seconds, new_best)

    def reset(self) -> None:
        """Forget everything."""
        self.levels.clear()

    def to_json(self) -> dict[str, Any]:
        """Encode for storage.

        Returns:
            JSON-ready mapping with a format version.
        """
        return {
            "version": STATS_VERSION,
            "stamp": self.stamp,
            "levels": {
                level.value: asdict(entry) for level, entry in self.levels.items()
            },
        }

    @classmethod
    def from_json(cls, data: object) -> Stats:
        """Decode stored statistics.

        Args:
            data: Decoded JSON.

        Returns:
            Statistics.

        Raises:
            ValueError: The data is not a supported statistics file.
        """
        if not isinstance(data, dict) or data.get("version") != STATS_VERSION:
            raise ValueError("Unsupported statistics format")
        levels = data["levels"]
        if not isinstance(levels, dict):
            raise ValueError("levels must be a mapping")
        stamp = data["stamp"]
        if not isinstance(stamp, str):
            raise ValueError("stamp must be a string")
        return cls(
            {Level(k): LevelStats.from_json(v) for k, v in levels.items()}, stamp
        )


def default_path(
    platform: str = sys.platform,
    environ: Mapping[str, str] = os.environ,
    home: Path | None = None,
) -> Path:
    """Return where statistics are stored for this user.

    ``MS5_STATS`` overrides the location (used by tests).

    Args:
        platform: ``sys.platform`` value.
        environ: Environment variables.
        home: Home directory; ``Path.home()`` if omitted.

    Returns:
        Path of the statistics file.
    """
    if environ.get(ENV_VAR):
        return Path(environ[ENV_VAR])
    home = home or Path.home()
    if platform == "darwin":
        base = home / "Library" / "Application Support"
    elif platform == "win32":
        base = Path(environ.get("APPDATA") or home / "AppData" / "Roaming")
    else:
        base = Path(environ.get("XDG_DATA_HOME") or home / ".local" / "share")
    return base / APP_DIR / "stats.json"


def load(path: Path) -> Stats:
    """Read statistics; a missing, corrupt or unsupported file gives empty ones.

    Args:
        path: Statistics file.

    Returns:
        Statistics.
    """
    try:
        return Stats.from_json(json.loads(path.read_text(encoding="utf-8")))
    except OSError, ValueError, KeyError, TypeError:
        return Stats()


def save(stats: Stats, path: Path) -> None:
    """Write statistics atomically, so a crash never leaves a partial file.

    Args:
        stats: Statistics to write.
        path: Statistics file.

    Raises:
        OSError: The file could not be written; any existing file is kept.
    """
    write_atomic(path, json.dumps(stats.to_json(), indent=1).encode("utf-8"))


class StatsRecorder:
    """Follow the current game and record it exactly once.

    Call ``start`` whenever a game is installed, ``mark_assisted`` when an
    assist is used and ``update`` after every move. Each recorded game is
    appended to the history, and the statistics are kept in step with it.
    """

    def __init__(
        self,
        path: Path | None = None,
        *,
        wall: Callable[[], float] = time.time,
        history: HistoryStore | None = None,
    ) -> None:
        """Load statistics, rebuilding them from the history if stale.

        Args:
            path: Statistics file; ``default_path()`` if omitted. The
                history is kept in a directory next to it.
            wall: Wall-clock time in epoch seconds.
            history: The history to use, instead of the one next to
                ``path``.
        """
        self.path = path if path is not None else default_path()
        self.history = history or HistoryStore(history_dir(self.path))
        self._wall = wall
        self.stats = load(self.path)
        stamp = self.history.stamp()
        if self.stats.stamp != stamp:
            self.stats = Stats.from_records(self.history.records())
            self.stats.stamp = stamp
            # The file is only a cache: failing to write it costs nothing.
            with suppress(OSError):
                save(self.stats, self.path)
        # Called with each record just after it is added to the history.
        self.listeners: list[Callable[[GameRecord], None]] = []
        self._game: Game | None = None
        self._level: Level | None = None
        self._mode: Mode | None = None
        self._assists: set[AssistKind] = set()
        self._misclick = False
        self._done = False
        # Personal bests, read from the history when first needed.
        self.bests = BestBook(self.history.records)
        # How the game recorded last compares with the best, if it won.
        self.last_comparison: BestComparison | None = None
        self.last_record: GameRecord | None = None
        self.listeners.append(self._note_best)
        # The ladder position, read from the history when first needed.
        self.ladder = Ladder(self.history.records)
        # How the game recorded last moved you on the ladder, if a rung.
        self.last_climb: Climb | None = None
        self.listeners.append(self._note_climb)
        # Records beyond time, read from the history when first needed.
        self.records = RecordBook(self.history.records)
        # The records the game recorded last beat, described.
        self.last_records: tuple[str, ...] = ()
        self.listeners.append(self._note_records)

    @property
    def level(self) -> Level | None:
        """Return the preset level the current game is recorded under.

        Returns:
            The level, or None for a custom board or before any game.
        """
        return self._level

    @property
    def mode(self) -> Mode | None:
        """Return the mode the current game is recorded under.

        Returns:
            The mode, or None for a custom board or before any game.
        """
        return self._mode

    @property
    def assisted(self) -> bool:
        """Return whether the current game counts as assisted.

        Returns:
            True after an assist was used or for a loaded game.
        """
        return bool(self._assists)

    @property
    def assists(self) -> frozenset[AssistKind]:
        """Return the assists the current game has had.

        Returns:
            Assist kinds, ``LOADED`` included for a loaded game.
        """
        return frozenset(self._assists)

    def start(
        self,
        game: Game,
        level: Level | None,
        assisted: bool = False,
        now: float = 0.0,
        *,
        mode: Mode | None = None,
        assists: Iterable[AssistKind] = (),
    ) -> Recorded | None:
        """Follow a new game, recording the previous one if abandoned.

        Args:
            game: The new game.
            level: Its preset level, or None for a custom board, a drill
                or a ladder rung.
            assisted: True for games loaded from a save.
            now: Current time in seconds; times an abandoned previous
                game.
            mode: The mode of a drill, rung, editor board or game
                without chording, recorded in the history only; None for
                a level game or a board that is not recorded.
            assists: Assists the game has already had, for a game
                resumed from its autosave.

        Returns:
            The abandoned previous game's record, if there was one.

        Raises:
            ValueError: Both a level and a mode are given, or the mode is
                a level mode.
        """
        if mode is not None and (level is not None or mode.kind is ModeKind.LEVEL):
            raise ValueError("A mode is only for games without a level")
        if level is not None:
            mode = Mode.of_level(level)
        previous = self.abandon(now)
        self._game, self._level, self._mode = game, level, mode
        self._assists = set(assists) | ({AssistKind.LOADED} if assisted else set())
        self._done = False
        self._misclick = False
        return previous

    @property
    def recorded(self) -> bool:
        """Return whether the current game has been recorded.

        Returns:
            True once it ended or was abandoned; nothing more is recorded
            for it, even when a losing move is undone.
        """
        return self._done

    def record_abandoned(
        self,
        *,
        mode: Mode | None,
        seconds: float,
        assists: Iterable[AssistKind],
        board: BoardRecord | None,
        moves: Sequence[Move] | None,
    ) -> Recorded | None:
        """Record a game of an earlier run as abandoned, without its ``Game``.

        Used when the player declines to resume an autosaved game.

        Args:
            mode: The mode it was recorded under; None for a custom board,
                which is not recorded.
            seconds: Time played.
            assists: Assists it had.
            board: Its board, for a full record.
            moves: Its moves, for a full record.

        Returns:
            What changed, or None for a custom board.
        """
        if mode is None:
            return None
        level = Level(mode.name) if mode.kind is ModeKind.LEVEL else None
        return self._append(
            mode, level, Outcome.ABANDONED, seconds, frozenset(assists), board, moves
        )

    def mark_misclick(self) -> None:
        """Note that the current game's losing move was a misclick.

        Only a loss recorded after this keeps the mark.
        """
        self._misclick = True

    def mark_assisted(self, kind: AssistKind) -> None:
        """Note that an assist was used in the current game.

        Args:
            kind: Which assist.
        """
        self._assists.add(kind)

    def update(self, now: float) -> Recorded | None:
        """Record the current game if it has just ended.

        Args:
            now: Current time in seconds.

        Returns:
            The record, once, when the game is won or lost.
        """
        game = self._game
        if game is None or self._done or not game.finished:
            return None
        outcome = Outcome.WON if game.status is GameStatus.WON else Outcome.LOST
        return self._record(game, outcome, now)

    def reset(self) -> None:
        """Forget all statistics and the whole history."""
        self.history.clear()
        self.bests = BestBook(self.history.records)
        self.last_comparison = None
        self.last_record = None
        self.ladder = Ladder(self.history.records)
        self.last_climb = None
        self.records = RecordBook(self.history.records)
        self.last_records = ()
        self.stats.reset()
        self.stats.stamp = self.history.stamp()
        save(self.stats, self.path)

    def _note_best(self, record: GameRecord) -> None:
        self.last_comparison = self.bests.add(record)

    def _note_climb(self, record: GameRecord) -> None:
        self.last_climb = self.ladder.add(record)

    def _note_records(self, record: GameRecord) -> None:
        self.last_records = self.records.add(record)

    def abandon(self, now: float) -> Recorded | None:
        """Record the current game as abandoned, if it was played.

        ``start`` does this too; calling it first lets the caller see the
        result (such as a ladder move) before choosing the next game.

        Args:
            now: Current time in seconds.

        Returns:
            The record, once, for a game in progress with an opened cell.
        """
        game = self._game
        if (
            game is None
            or self._done
            or game.status is not GameStatus.PLAYING
            or not game.revealed
        ):
            return None
        return self._record(game, Outcome.ABANDONED, now)

    def _record(self, game: Game, outcome: Outcome, now: float) -> Recorded | None:
        self._done = True
        mode = self._mode
        if mode is None:
            return None
        seconds = game.elapsed(now)
        generated = game.generated
        assert generated is not None  # a recorded game has started
        board = moves = proof = None
        if game.replayable:
            request = generated.request
            board = BoardRecord(
                request.width,
                request.height,
                tuple(sorted(generated.board.mines)),
                request.first_click,
                request.hex,
            )
            moves = game.moves
            proof = generated.metrics()
        return self._append(
            mode,
            self._level,
            outcome,
            seconds,
            frozenset(self._assists),
            board,
            moves,
            misclick=self._misclick,
            proof=proof,
        )

    def _append(
        self,
        mode: Mode,
        level: Level | None,
        outcome: Outcome,
        seconds: float,
        assists: frozenset[AssistKind],
        board: BoardRecord | None,
        moves: Sequence[Move] | None,
        misclick: bool = False,
        proof: ProofMetrics | None = None,
    ) -> Recorded:
        record = GameRecord.new(
            mode=mode,
            level=level,
            outcome=outcome,
            seconds=seconds,
            assists=assists,
            ended=self._wall(),
            board=board,
            moves=moves,
            misclick=misclick,
            proof=proof,
        )
        self.history.append(record)
        self.last_record = record
        for listener in self.listeners:
            listener(record)
        if level is None:
            won = outcome is Outcome.WON
            comparison = self.last_comparison
            return Recorded(
                mode,
                None,
                outcome,
                bool(assists),
                seconds if won else None,
                comparison is not None and comparison.new_best,
            )
        result = self.stats.record(
            level,
            outcome,
            seconds if outcome is Outcome.WON else None,
            bool(assists),
        )
        self.stats.stamp = self.history.stamp()
        save(self.stats, self.path)
        return result
