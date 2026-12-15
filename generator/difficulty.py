from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from solver import Rule, Tier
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
    ``max_tier`` and ``min_overlap`` Overlap steps.
    """

    max_tier: Tier
    min_top_steps: int = 0
    min_overlap: int = 0

    def deficit(self, steps: tuple[ProofStep, ...]) -> int:
        """Measure how far a proof falls short of the floor.

        Args:
            steps: Proof steps.

        Returns:
            Missing top-tier steps plus missing Overlap steps; 0 when
            the floor is met.
        """
        by_tier = [0, 0, 0, 0]
        for step in steps:
            by_tier[step.tier] += 1
        overlap = sum(1 for step in steps if step.rule is Rule.OVERLAP)
        return self.deficit_from_counts(by_tier, overlap)

    def deficit_from_counts(self, steps_by_tier: Sequence[int], overlap: int) -> int:
        """Measure the floor deficit from step counts alone.

        Args:
            steps_by_tier: Number of steps at each tier, indexed by tier.
            overlap: Number of Overlap steps.

        Returns:
            Missing top-tier steps plus missing Overlap steps.
        """
        top = steps_by_tier[self.max_tier]
        return max(0, self.min_top_steps - top) + max(0, self.min_overlap - overlap)

    def floor_met(self, steps: tuple[ProofStep, ...]) -> bool:
        """Determine whether a proof meets the difficulty floor.

        Args:
            steps: Proof steps.

        Returns:
            True when the deficit is zero.
        """
        return self.deficit(steps) == 0


@dataclass(frozen=True, slots=True)
class Preset:
    """A standard board size with its difficulty."""

    width: int
    height: int
    mines: int
    difficulty: Difficulty


PRESETS: dict[Level, Preset] = {
    Level.BEGINNER: Preset(9, 9, 10, Difficulty(Tier.T0)),
    Level.INTERMEDIATE: Preset(16, 16, 40, Difficulty(Tier.T1, min_top_steps=3)),
    Level.ADVANCED: Preset(
        16, 16, 40, Difficulty(Tier.T1, min_top_steps=10, min_overlap=3)
    ),
    Level.EXPERT: Preset(30, 16, 99, Difficulty(Tier.T2, min_top_steps=1)),
    Level.MASTER: Preset(30, 16, 99, Difficulty(Tier.T3, min_top_steps=1)),
}
