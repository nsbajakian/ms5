"""Per-mode records beyond time: fewest clicks, best efficiency, no-flag runs.

The history is the single source of truth, as for the best times
(``game.bests``). Records are kept for every mode (``Mode.key``) and
only from unassisted games, so they always mean unaided play:

- *Fewest clicks*: the fewest clicks (reveals and chords, as in the
  game's summary) of a win.
- *Best efficiency*: the highest efficiency of a win, the board's
  minimum clicks over the clicks made (above 100% when chords saved
  clicks). Records from before efficiency was kept have none.
- *No-flag run*: wins in a row without placing a single flag. Any other
  unassisted game (a loss, an abandoned game or a win with a flag) ends
  the run. The longest run is the record; the current run is shown
  beside it.
- *Pace*: recent win times over the times expected from the wins
  before them (``game.expected``); under 100% is faster.

Pruned records keep their summary, so they count fully. A win whose
summary is unknown (no clicks recorded) counts as played and won, sets
no click or efficiency record and ends the no-flag run.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Final

from generator import Level

from .expected import Pace
from .history import GameRecord, ModeKind, Outcome
from .skills import mode_label

RECORD_COLUMNS: Final = (
    "Mode",
    "Won/played",
    "Best time",
    "Fewest clicks",
    "Best efficiency",
    "No-flag wins (best/now)",
    "Misclicks",
    "Pace",
)


@dataclass(slots=True)
class ModeRecords:
    """The records of one mode, from its unassisted games."""

    label: str
    played: int = 0
    won: int = 0
    best_time: float | None = None
    fewest_clicks: int | None = None
    best_efficiency: float | None = None
    flagless_run: int = 0
    best_flagless_run: int = 0
    misclicks: int = 0
    pace: Pace = field(default_factory=Pace)

    def add(self, record: GameRecord) -> tuple[str, ...]:
        """Count one unassisted game.

        Args:
            record: The game, unassisted and of this mode.

        Returns:
            The click, efficiency and run records it beat, described
            for the player; a record set for the first time is not
            news and is left out (the best time has its own notice).
        """
        self.played += 1
        summary = record.summary
        known = summary.clicks > 0
        if record.outcome is not Outcome.WON:
            self.flagless_run = 0
            self.misclicks += record.misclick
            return ()
        self.won += 1
        self.pace.add(summary, record.seconds)
        if self.best_time is None or record.seconds < self.best_time:
            self.best_time = record.seconds
        beaten: list[str] = []
        clicks = summary.clicks if known else None
        held = self.fewest_clicks
        if clicks is not None and (held is None or clicks < held):
            self.fewest_clicks = clicks
            if held is not None:
                beaten.append(f"fewest clicks {clicks} (was {held})")
        ratio = summary.efficiency
        best = self.best_efficiency
        if ratio is not None and (best is None or ratio > best):
            self.best_efficiency = ratio
            if best is not None:
                beaten.append(f"best efficiency {ratio:.0%} (was {best:.0%})")
        if known and summary.flags_placed == 0:
            self.flagless_run += 1
        else:
            self.flagless_run = 0
        longest = self.best_flagless_run
        if self.flagless_run > longest:
            self.best_flagless_run = self.flagless_run
            if longest:
                beaten.append(f"{self.flagless_run} wins in a row without flags")
        return tuple(beaten)

    def row(self) -> tuple[str, ...]:
        """Format the records for the Statistics table.

        Returns:
            One string per ``RECORD_COLUMNS`` entry; ``-`` where unknown.
        """
        time = self.best_time
        clicks = self.fewest_clicks
        ratio = self.best_efficiency
        pace = self.pace.pace
        return (
            self.label,
            f"{self.won}/{self.played}",
            "-" if time is None else f"{time:.1f} s",
            "-" if clicks is None else str(clicks),
            "-" if ratio is None else f"{ratio:.0%}",
            f"{self.best_flagless_run}/{self.flagless_run}",
            str(self.misclicks),
            "-" if pace is None else f"{pace:.0%}",
        )


def _order(key: str, index: int) -> tuple[int, int]:
    # Levels first, then levels without chording, then hex levels, each in
    # level order; every other mode after them, in order of first appearance.
    kind, _, name = key.partition(":")
    levels = [level.value for level in Level]
    if kind == ModeKind.LEVEL and name in levels:
        return 0, levels.index(name)
    if kind == ModeKind.NOCHORD and name in levels:
        return 1, levels.index(name)
    if kind == ModeKind.HEX and name in levels:
        return 2, levels.index(name)
    return 3, index


@dataclass(slots=True)
class RecordBook:
    """The records of every mode, read from the history once.

    The records come from ``loader``, called the first time they are
    needed. After that ``add`` keeps the book in step as games are
    recorded, so the history is not read again.
    """

    loader: Callable[[], Iterable[GameRecord]]
    _modes: dict[str, ModeRecords] | None = field(default=None, init=False)
    # The expected time of the game added last, when it was a win that had one.
    last_expected: float | None = field(default=None, init=False)

    def get(self, key: str) -> ModeRecords | None:
        """Return a mode's records.

        Args:
            key: ``Mode.key``.

        Returns:
            Its records, or None before its first unassisted game.
        """
        return self._load(None).get(key)

    def add(self, record: GameRecord) -> tuple[str, ...]:
        """Take a newly recorded game into account.

        It may already be in the history, which is ignored when the book
        reads it for the first time.

        Args:
            record: The record just added.

        Returns:
            The records it beat (see ``ModeRecords.add``); none for an
            assisted game.
        """
        modes = self._load(record.id)
        self.last_expected = None
        if record.assisted:
            return ()
        beaten = _count(modes, record)
        if record.outcome is Outcome.WON:
            self.last_expected = modes[record.mode.key].pace.last_expected
        return beaten

    def rows(self) -> list[tuple[str, ...]]:
        """Format every mode's records for the Statistics table.

        Returns:
            One row per mode with an unassisted game: the levels, then
            the levels without chording, then the other modes in the
            order they were first played.
        """
        modes = self._load(None)
        order = {key: _order(key, index) for index, key in enumerate(modes)}
        return [modes[key].row() for key in sorted(modes, key=order.__getitem__)]

    def _load(self, skip: str | None) -> dict[str, ModeRecords]:
        if self._modes is None:
            modes: dict[str, ModeRecords] = {}
            for record in self.loader():
                if record.id != skip and not record.assisted:
                    _count(modes, record)
            self._modes = modes
        return self._modes


def _count(modes: dict[str, ModeRecords], record: GameRecord) -> tuple[str, ...]:
    entry = modes.get(record.mode.key)
    if entry is None:
        entry = modes[record.mode.key] = ModeRecords(mode_label(record))
    return entry.add(record)


def describe_records(beaten: Iterable[str]) -> str:
    """Write the notice for records a game beat.

    Args:
        beaten: What ``RecordBook.add`` returned.

    Returns:
        For example ``New record: fewest clicks 31 (was 36).``; empty
        when nothing was beaten.
    """
    items = list(beaten)
    if not items:
        return ""
    word = "record" if len(items) == 1 else "records"
    return f"New {word}: {'; '.join(items)}."
