from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from solver import RULE_TIERS, Rule, Tier
from solver.proof import ProofStep


class Level(StrEnum):
    """Name the difficulty levels."""

    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"
    EXPERT = "expert"
    MASTER = "master"


@dataclass(frozen=True, slots=True)
class Difficulty:
    """Bound the reasoning a board requires.

    The ceiling is ``max_tier``: boards are solvable using only tiers up
    to it. The floor requires at least ``min_top_steps`` steps at
    ``max_tier``, ``min_overlap`` Overlap steps and ``min_focus_steps``
    steps by the ``focus`` rule (used by drills). The optional maxima
    cap the top-tier and Overlap counts, so that a level does not produce
    boards that meet the next level's floor.
    """

    max_tier: Tier
    min_top_steps: int = 0
    min_overlap: int = 0
    max_top_steps: int | None = None
    max_overlap: int | None = None
    focus: Rule | None = None
    min_focus_steps: int = 0

    def __post_init__(self) -> None:
        """Check that the focus rule is usable at this ceiling.

        Raises:
            ValueError: The focus rule needs a tier above ``max_tier``, or a
                focus count is given without a focus rule.
        """
        if self.focus is None:
            if self.min_focus_steps:
                raise ValueError("min_focus_steps needs a focus rule")
        elif RULE_TIERS[self.focus] > self.max_tier:
            raise ValueError("The focus rule is above the tier ceiling")

    def deficit(self, steps: tuple[ProofStep, ...]) -> int:
        """Measure how far a proof is outside the difficulty bounds.

        Args:
            steps: Proof steps.

        Returns:
            Steps missing below the floor plus steps in excess of the
            maxima; 0 when the bounds are met.
        """
        rules = list(Rule)
        counts = [0] * len(rules)
        for step in steps:
            counts[rules.index(step.rule)] += 1
        return self.deficit_from_counts(counts)

    def deficit_from_counts(self, steps_by_rule: Sequence[int]) -> int:
        """Measure the bounds deficit from step counts alone.

        Args:
            steps_by_rule: Number of steps by each rule, in ``Rule`` order.

        Returns:
            Missing top-tier, Overlap and focus steps below the floor, plus
            excess top-tier and Overlap steps above the maxima.
        """
        by_rule = dict(zip(Rule, steps_by_rule, strict=True))
        top = sum(n for rule, n in by_rule.items() if RULE_TIERS[rule] == self.max_tier)
        overlap = by_rule[Rule.OVERLAP]
        deficit = max(0, self.min_top_steps - top) + max(0, self.min_overlap - overlap)
        if self.focus is not None:
            deficit += max(0, self.min_focus_steps - by_rule[self.focus])
        if self.max_top_steps is not None:
            deficit += max(0, top - self.max_top_steps)
        if self.max_overlap is not None:
            deficit += max(0, overlap - self.max_overlap)
        return deficit

    def floor_met(self, steps: tuple[ProofStep, ...]) -> bool:
        """Determine whether a proof meets the floor and the maxima.

        Args:
            steps: Proof steps.

        Returns:
            True when the deficit is zero.
        """
        return self.deficit(steps) == 0


@dataclass(frozen=True, slots=True)
class Preset:
    """A standard board size with its difficulty; ``hex`` for hexagons."""

    width: int
    height: int
    mines: int
    difficulty: Difficulty
    hex: bool = False


PRESETS: dict[Level, Preset] = {
    Level.BEGINNER: Preset(9, 9, 10, Difficulty(Tier.T0)),
    # Intermediate's maxima sit well below Advanced's floor (10 T1 steps,
    # 3 Overlap), so the two levels separate on score (R8).
    Level.INTERMEDIATE: Preset(
        16,
        16,
        40,
        Difficulty(Tier.T1, min_top_steps=3, max_top_steps=7, max_overlap=1),
    ),
    Level.ADVANCED: Preset(
        16, 16, 40, Difficulty(Tier.T1, min_top_steps=10, min_overlap=3)
    ),
    Level.EXPERT: Preset(30, 16, 99, Difficulty(Tier.T2, min_top_steps=1)),
    Level.MASTER: Preset(30, 16, 99, Difficulty(Tier.T3, min_top_steps=1)),
}

# The levels on hex boards. With six neighbors, deductions past Zero and
# Full are rarer than on square boards, so the floors are lower: about
# one hex board in ten meets Advanced's square floor of 10 Subset or
# Overlap steps. Intermediate's maximum sits below Advanced's floor, and
# the denser 16 by 16 boards make those steps likelier.
HEX_PRESETS: dict[Level, Preset] = {
    Level.BEGINNER: Preset(9, 9, 10, Difficulty(Tier.T0), hex=True),
    Level.INTERMEDIATE: Preset(
        16,
        16,
        44,
        Difficulty(Tier.T1, min_top_steps=1, max_top_steps=2, max_overlap=0),
        hex=True,
    ),
    Level.ADVANCED: Preset(16, 16, 48, Difficulty(Tier.T1, min_top_steps=3), hex=True),
    Level.EXPERT: Preset(30, 16, 99, Difficulty(Tier.T2, min_top_steps=1), hex=True),
    Level.MASTER: Preset(30, 16, 99, Difficulty(Tier.T3, min_top_steps=1), hex=True),
}
