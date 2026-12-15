from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DifficultyTarget:
    """Define minimum proof-complexity requirements.

    Used to validate that generated proofs satisfy a target
    difficulty level.
    """

    min_depth: int
    min_deductions: int
    min_frontier: int
    min_overlap_steps: int
    min_branching_factor: int


BEGINNER = DifficultyTarget(
    min_depth=1,
    min_deductions=1,
    min_frontier=2,
    min_overlap_steps=0,
    min_branching_factor=1,
)

INTERMEDIATE = DifficultyTarget(
    min_depth=3,
    min_deductions=5,
    min_frontier=4,
    min_overlap_steps=0,
    min_branching_factor=2,
)

ADVANCED = DifficultyTarget(
    min_depth=6,
    min_deductions=10,
    min_frontier=8,
    min_overlap_steps=2,
    min_branching_factor=4,
)

EXPERT = DifficultyTarget(
    min_depth=12,
    min_deductions=20,
    min_frontier=12,
    min_overlap_steps=5,
    min_branching_factor=7,
)

MASTER = DifficultyTarget(
    min_depth=20,
    min_deductions=35,
    min_frontier=20,
    min_overlap_steps=8,
    min_branching_factor=10,
)
