"""Training: drills for one rule, the progression ladder and its advice.

A *drill* is a small board that needs one focus rule several times
(``Difficulty.focus``). The *ladder* is a row of graded boards (rungs)
from Beginner to Master, with steps between the presets: a win moves you
up a rung, two losses in a row move you down. *Recommended* is the drill
for the rule you miss most often, from the skill analysis of your
recent games (``game.skills``).

Drill and rung games are recorded in the history under their own mode,
``Mode(DRILL, rule)`` and ``Mode(RUNG, number)``, so they have their own
bests and skill reports and never touch the main statistics. The
ladder's position is derived from those records, like everything else.

Ladder rules:

- An unassisted win moves you up one rung (not past the top) and clears
  the losses.
- A loss counts toward moving down, assisted or not; abandoning a game
  counts as a loss. Two losses in a row on a rung move you down one
  (not below the first) and clear the count.
- An assisted win changes nothing.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Final

from generator import PRESETS, Difficulty, Level, Preset
from solver import RULE_TIERS, Rule, Tier

from .history import GameRecord, Mode, ModeKind, Outcome
from .skills import report_of, totals, weakest_rule

LOSSES_TO_DROP: Final = 2
RECENT_GAMES: Final = 100


@dataclass(frozen=True, slots=True)
class Drill:
    """A small board that needs one rule several times."""

    rule: Rule
    preset: Preset

    @property
    def mode(self) -> Mode:
        """Return the mode drill games are recorded under.

        Returns:
            ``Mode(DRILL, rule name)``.
        """
        return Mode(ModeKind.DRILL, self.rule.value)

    @property
    def label(self) -> str:
        """Name the drill for people.

        Returns:
            For example ``Subset drill``.
        """
        return f"{self.rule.value} drill"


def _drill(
    rule: Rule, width: int, mines: int, steps: int, max_overlap: int | None = None
) -> Drill:
    difficulty = Difficulty(
        RULE_TIERS[rule], focus=rule, min_focus_steps=steps, max_overlap=max_overlap
    )
    return Drill(rule, Preset(width, width, mines, difficulty))


# Sizes and counts were measured to generate in well under a second from
# any first click (see overall_plan.md); larger focus counts for Region
# and Global often find no board at all on boards this small.
DRILLS: Final[dict[Rule, Drill]] = {
    drill.rule: drill
    for drill in (
        _drill(Rule.ZERO, 9, 10, 12),
        _drill(Rule.FULL, 9, 14, 12),
        # No Overlap, so every pair deduction is a plain Subset.
        _drill(Rule.SUBSET, 9, 14, 6, max_overlap=0),
        _drill(Rule.OVERLAP, 9, 14, 4),
        _drill(Rule.REGION, 9, 15, 1),
        _drill(Rule.GLOBAL, 9, 14, 1),
    )
}


@dataclass(frozen=True, slots=True)
class Rung:
    """One step of the ladder.

    ``level`` names the preset the rung plays exactly, if any.
    """

    number: int
    preset: Preset
    level: Level | None = None

    @property
    def mode(self) -> Mode:
        """Return the mode rung games are recorded under.

        Returns:
            ``Mode(RUNG, number)``.
        """
        return Mode(ModeKind.RUNG, str(self.number))

    @property
    def label(self) -> str:
        """Name the rung for people.

        Returns:
            For example ``Rung 4 of 9 (Intermediate)``.
        """
        text = f"Rung {self.number} of {len(RUNGS)}"
        if self.level is not None:
            text += f" ({self.level.value.title()})"
        return text


def _rungs() -> tuple[Rung, ...]:
    between = {
        # After Beginner: the first pair deductions, on a small board.
        2: Preset(9, 9, 12, Difficulty(Tier.T1, min_top_steps=1)),
        3: Preset(12, 12, 24, Difficulty(Tier.T1, min_top_steps=2, max_overlap=1)),
        # After Advanced: the first Region deductions, on a narrower board.
        6: Preset(20, 16, 60, Difficulty(Tier.T2, min_top_steps=1)),
        # After Expert: several Region steps before Master's Global ones.
        8: Preset(30, 16, 99, Difficulty(Tier.T2, min_top_steps=3)),
    }
    presets = iter(Level)
    rungs = []
    for number in range(1, 10):
        if number in between:
            rungs.append(Rung(number, between[number]))
        else:
            level = next(presets)
            rungs.append(Rung(number, PRESETS[level], level))
    return tuple(rungs)


RUNGS: Final[tuple[Rung, ...]] = _rungs()


def rung_of(mode: Mode) -> int | None:
    """Find the ladder index a mode was played at.

    Args:
        mode: A record's mode.

    Returns:
        The index into ``RUNGS``, or None for another kind of game or a
        rung that no longer exists.
    """
    if mode.kind is not ModeKind.RUNG or not mode.name.isdecimal():
        return None
    index = int(mode.name) - 1
    return index if 0 <= index < len(RUNGS) else None


@dataclass(frozen=True, slots=True)
class LadderState:
    """Where you are on the ladder.

    ``rung`` is an index into ``RUNGS``; ``losses`` counts the losses in
    a row on it.
    """

    rung: int = 0
    losses: int = 0

    @property
    def current(self) -> Rung:
        """Return the rung to play next.

        Returns:
            The rung.
        """
        return RUNGS[self.rung]

    def after(self, record: GameRecord) -> LadderState:
        """Apply one recorded game (see the module rules).

        A game played on another rung than this state's (which only an
        edited history gives) counts from that rung.

        Args:
            record: A history record.

        Returns:
            The new state; this one for games that are not rung games.
        """
        played = rung_of(record.mode)
        if played is None:
            return self
        losses = self.losses if played == self.rung else 0
        if record.outcome is Outcome.WON:
            if record.assisted:
                return LadderState(played, losses)
            return LadderState(min(played + 1, len(RUNGS) - 1))
        if losses + 1 >= LOSSES_TO_DROP:
            return LadderState(max(played - 1, 0))
        return LadderState(played, losses + 1)


@dataclass(frozen=True, slots=True)
class Climb:
    """How one rung game moved you."""

    before: LadderState
    after: LadderState

    def describe(self) -> str:
        """Write the notice shown after a rung game.

        Returns:
            A short text without leading spaces.
        """
        if self.after.rung > self.before.rung:
            return f"Up to {self.after.current.label}."
        if self.after.rung < self.before.rung:
            return f"Down to {self.after.current.label}."
        if self.after.losses:
            return "One more loss in a row moves you down a rung."
        return f"Still on {self.after.current.label}."


class Ladder:
    """Your ladder position, read from the history once.

    Like ``BestBook``: the records come from ``loader`` the first time
    the state is needed, and ``add`` keeps it in step after that.
    """

    def __init__(self, loader: Callable[[], Iterable[GameRecord]]) -> None:
        """Create a ladder that has not read anything yet.

        Args:
            loader: Gives the history's records, oldest first.
        """
        self._loader = loader
        self._state: LadderState | None = None

    @property
    def state(self) -> LadderState:
        """Return where you are now.

        Returns:
            The ladder state.
        """
        return self._load(None)

    def add(self, record: GameRecord) -> Climb | None:
        """Take a newly recorded game into account.

        It may already be in the history, which is ignored when the
        ladder reads it for the first time.

        Args:
            record: The record just added.

        Returns:
            How it moved you, or None for a game that is not a rung game.
        """
        before = self._load(record.id)
        if rung_of(record.mode) is None:
            return None
        self._state = before.after(record)
        return Climb(before, self._state)

    def _load(self, skip: str | None) -> LadderState:
        if self._state is None:
            state = LadderState()
            for record in self._loader():
                if record.id != skip:
                    state = state.after(record)
            self._state = state
        return self._state


def recommended(records: Iterable[GameRecord]) -> Drill | None:
    """Pick the drill for the rule you miss most often lately.

    Only the newest ``RECENT_GAMES`` unassisted games with a skill report
    count, so the advice follows your progress.

    Args:
        records: History records, oldest first.

    Returns:
        The drill for the weakest rule, or None while nothing was missed.
    """
    recent = deque(
        (r for r in records if not r.assisted and report_of(r) is not None),
        maxlen=RECENT_GAMES,
    )
    rule = weakest_rule(totals(recent))
    return None if rule is None else DRILLS[rule]
