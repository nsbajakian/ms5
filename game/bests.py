"""Personal bests: the best run of each mode, its split times and its curve.

The history is the single source of truth. A mode's best is its fastest
unassisted win (the earliest one on a tie), the same rule as
``best_holders`` and the best time in the statistics. Everything here is
derived from the best record's moves, which stay in the history for as
long as the record holds the best.

A run's *progress curve* is the share of the board's safe cells that were
open as a function of game-clock time. Its *splits* are the times at
which that share first reached 25%, 50% and 75%. The ghost of a best run
is its curve read at the current game's clock; it says nothing about the
board being played, so it is not an assist.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from .history import GameRecord, Outcome
from .moves import FLAG_KINDS, MARK_KINDS, Move, MoveKind

SPLIT_PERCENTS = (25, 50, 75)


@dataclass(frozen=True, slots=True)
class ProgressCurve:
    """The share of safe cells open over time, as a step function.

    ``times`` never fall and ``fractions`` are the share open from each
    time on, between 0 and 1.
    """

    times: tuple[float, ...]
    fractions: tuple[float, ...]

    def fraction_at(self, seconds: float) -> float:
        """Return the share of safe cells open at a game-clock time.

        Args:
            seconds: Game-clock time.

        Returns:
            The share open after the last move made by then, 0 before
            the first move.
        """
        index = bisect_right(self.times, seconds)
        return self.fractions[index - 1] if index else 0.0

    def time_to_reach(self, fraction: float) -> float | None:
        """Return when the share first reached a value.

        Args:
            fraction: Share of safe cells, from 0 to 1.

        Returns:
            Game-clock time, or None if the curve never gets that far.
        """
        for seconds, value in zip(self.times, self.fractions, strict=True):
            if value >= fraction:
                return seconds
        return None


def safe_cells(record: GameRecord) -> int | None:
    """Count the cells of a record's board that hold no mine.

    Args:
        record: A history record.

    Returns:
        The count, or None for a record without its board.
    """
    board = record.board
    return None if board is None else board.width * board.height - len(board.mines)


def progress_curve(record: GameRecord) -> ProgressCurve | None:
    """Work out a run's progress curve from its moves.

    Undos are applied, as in ``opened_cells``.

    Args:
        record: A history record.

    Returns:
        The curve, or None for a record without moves.
    """
    safe = safe_cells(record)
    if safe is None or record.moves is None or safe <= 0:
        return None
    moves: tuple[Move, ...] = record.moves
    times: list[float] = []
    fractions: list[float] = []
    count = 0
    for index, move in enumerate(moves):
        if move.kind is MoveKind.UNDO:
            count -= len(moves[index - 1].opened)
        else:
            count += len(move.opened)
        if move.kind in FLAG_KINDS | MARK_KINDS:
            continue
        times.append(move.at)
        fractions.append(count / safe)
    return ProgressCurve(tuple(times), tuple(fractions))


def split_times(curve: ProgressCurve | None) -> tuple[float | None, ...]:
    """Find when a run reached 25%, 50% and 75% of the safe cells.

    Args:
        curve: The run's progress curve, if it has one.

    Returns:
        One time per ``SPLIT_PERCENTS`` entry; None where unknown.
    """
    if curve is None:
        return (None,) * len(SPLIT_PERCENTS)
    return tuple(curve.time_to_reach(p / 100) for p in SPLIT_PERCENTS)


@dataclass(frozen=True, slots=True)
class PersonalBest:
    """The best run of a mode.

    ``curve`` is None, and the splits are unknown, for a record whose
    moves were not kept.
    """

    key: str
    record_id: str
    seconds: float
    splits: tuple[float | None, ...]
    curve: ProgressCurve | None

    @classmethod
    def of(cls, record: GameRecord) -> PersonalBest:
        """Describe a record as a best.

        Args:
            record: A won, unassisted record.

        Returns:
            The best.
        """
        curve = progress_curve(record)
        return cls(
            record.mode.key, record.id, record.seconds, split_times(curve), curve
        )


@dataclass(frozen=True, slots=True)
class BestComparison:
    """How a newly recorded win compares with the best.

    ``best`` is the best after the game (the game itself when
    ``new_best``) and ``previous`` the one before it, if any.
    """

    seconds: float
    new_best: bool
    best: PersonalBest
    previous: PersonalBest | None


def _counts(record: GameRecord) -> bool:
    return record.outcome is Outcome.WON and not record.assisted


class BestBook:
    """The bests of every mode, read from the history once.

    The records come from ``loader``, called the first time a best is
    needed. After that ``add`` keeps the book in step as games are
    recorded, so the history is not read again.
    """

    def __init__(self, loader: Callable[[], Iterable[GameRecord]]) -> None:
        """Create a book that has not read anything yet.

        Args:
            loader: Gives the history's records, oldest first.
        """
        self._loader = loader
        self._bests: dict[str, PersonalBest] | None = None

    def get(self, key: str) -> PersonalBest | None:
        """Return a mode's best.

        Args:
            key: ``Mode.key``.

        Returns:
            Its best, or None before the first unassisted win.
        """
        return self._load(None).get(key)

    def bests(self) -> dict[str, PersonalBest]:
        """Return every mode's best.

        Returns:
            A copy, by mode key.
        """
        return dict(self._load(None))

    def add(self, record: GameRecord) -> BestComparison | None:
        """Take a newly recorded game into account.

        It may already be in the history, which is ignored when the book
        reads it for the first time.

        Args:
            record: The record just added.

        Returns:
            How the game compares with the best, or None for a game that
            is not an unassisted win.
        """
        bests = self._load(record.id)
        if not _counts(record):
            return None
        previous = bests.get(record.mode.key)
        new_best = previous is None or record.seconds < previous.seconds
        if new_best:
            bests[record.mode.key] = PersonalBest.of(record)
        return BestComparison(
            record.seconds, new_best, bests[record.mode.key], previous
        )

    def _load(self, skip: str | None) -> dict[str, PersonalBest]:
        if self._bests is None:
            held: dict[str, GameRecord] = {}
            for record in self._loader():
                if record.id == skip or not _counts(record):
                    continue
                best = held.get(record.mode.key)
                if best is None or record.seconds < best.seconds:
                    held[record.mode.key] = record
            self._bests = {k: PersonalBest.of(r) for k, r in held.items()}
        return self._bests


def describe_comparison(comparison: BestComparison) -> str:
    """Write the notice for a win, with its split times.

    A new best gives the time and the 25%, 50% and 75% splits, each with
    its change from the previous best's split. Any other win gives the
    time and how far it was from the best.

    Args:
        comparison: The win's comparison.

    Returns:
        A short text without leading spaces.
    """
    if not comparison.new_best:
        gap = comparison.seconds - comparison.best.seconds
        return f"{comparison.seconds:.1f} s: {gap:+.1f} s on your best"
    before = comparison.previous.splits if comparison.previous else ()
    parts = []
    for index, split in enumerate(comparison.best.splits):
        if split is None:
            continue
        text = f"{SPLIT_PERCENTS[index]}% {split:.1f} s"
        earlier = before[index] if index < len(before) else None
        if earlier is not None:
            text += f" {split - earlier:+.1f}"
        parts.append(text)
    detail = f" ({', '.join(parts)})" if parts else ""
    return f"New best time! {comparison.seconds:.1f} s{detail}"


@dataclass(frozen=True, slots=True)
class Ghost:
    """What the ghost strip shows: two shares of the safe cells and a text."""

    mine: float
    ghost: float
    text: str


def ghost_state(
    best: PersonalBest, opened: int, safe: int, elapsed: float
) -> Ghost | None:
    """Compare a game in progress with the best run at the same clock.

    Args:
        best: The best run to race.
        opened: Safe cells open now.
        safe: Safe cells on the board.
        elapsed: The game clock now, in seconds.

    Returns:
        Both shares and how far ahead or behind the game is, measured in
        seconds the best run needed to reach the same share; None when
        the best has no curve to race.
    """
    curve = best.curve
    if curve is None or safe <= 0:
        return None
    mine = min(opened / safe, 1.0)
    ghost = curve.fraction_at(elapsed)
    reached = curve.time_to_reach(mine)
    text = f"You {mine:.0%}  Ghost {ghost:.0%}"
    if reached is not None:
        gap = elapsed - reached
        if abs(gap) < 0.05:
            text += "  level"
        else:
            text += f"  {abs(gap):.1f} s {'behind' if gap > 0 else 'ahead'}"
    return Ghost(mine, ghost, text)
