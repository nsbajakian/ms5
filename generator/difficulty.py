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
    ``max_tier`` and ``min_overlap`` Overlap steps. The optional maxima
    cap those counts, so that a level does not produce boards that meet
    the next level's floor.
    """

    max_tier: Tier
    min_top_steps: int = 0
    min_overlap: int = 0
    max_top_steps: int | None = None
    max_overlap: int | None = None

    def deficit(self, steps: tuple[ProofStep, ...]) -> int:
        """Measure how far a proof is outside the difficulty bounds.

        Args:
            steps: Proof steps.

        Returns:
            Steps missing below the floor plus steps in excess of the
            maxima; 0 when the bounds are met.
        """
        by_tier = [0, 0, 0, 0]
        for step in steps:
            by_tier[step.tier] += 1
        overlap = sum(1 for step in steps if step.rule is Rule.OVERLAP)
        return self.deficit_from_counts(by_tier, overlap)

    def deficit_from_counts(self, steps_by_tier: Sequence[int], overlap: int) -> int:
        """Measure the bounds deficit from step counts alone.

        Args:
            steps_by_tier: Number of steps at each tier, indexed by tier.
            overlap: Number of Overlap steps.

        Returns:
            Missing top-tier and Overlap steps below the floor, plus
            excess ones above the maxima.
        """
        top = steps_by_tier[self.max_tier]
        deficit = max(0, self.min_top_steps - top) + max(0, self.min_overlap - overlap)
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
    """A standard board size with its difficulty."""

    width: int
    height: int
    mines: int
    difficulty: Difficulty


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
