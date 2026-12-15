from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum, StrEnum

from .constraint import Constraint


class Tier(IntEnum):
    """Order reasoning by difficulty."""

    T0 = 0
    T1 = 1
    T2 = 2
    T3 = 3


class Rule(StrEnum):
    """Name the deduction rules."""

    ZERO = "Zero"
    FULL = "Full"
    SUBSET = "Subset"
    OVERLAP = "Overlap"
    REGION = "Region"
    GLOBAL = "Global"


RULE_TIERS: dict[Rule, Tier] = {
    Rule.ZERO: Tier.T0,
    Rule.FULL: Tier.T0,
    Rule.SUBSET: Tier.T1,
    Rule.OVERLAP: Tier.T1,
    Rule.REGION: Tier.T2,
    Rule.GLOBAL: Tier.T3,
}


@dataclass(frozen=True, slots=True)
class ProofStep:
    """Record one deduction: its premises and conclusions.

    ``revealed`` lists cells opened as a consequence of the step
    (the proven-safe cells plus any zero cascade). It is empty when
    no oracle was available.
    """

    rule: Rule
    premises: tuple[Constraint, ...]
    safe: frozenset[int] = frozenset()
    mines: frozenset[int] = frozenset()
    revealed: frozenset[int] = frozenset()

    def __post_init__(self) -> None:
        """Validate the step's shape.

        Raises:
            ValueError: The step has no premises, no conclusions, or a
                cell concluded both safe and mine.
        """
        if not self.premises:
            raise ValueError("A proof step needs at least one premise")
        if not self.safe and not self.mines:
            raise ValueError("A proof step needs at least one conclusion")
        if self.safe & self.mines:
            raise ValueError("A cell cannot be both safe and a mine")

    @property
    def tier(self) -> Tier:
        """Return the tier of the step's rule.

        Returns:
            Rule tier.
        """
        return RULE_TIERS[self.rule]

    @property
    def conclusions(self) -> frozenset[int]:
        """Return every cell the step decides.

        Returns:
            Safe and mine cells together.
        """
        return self.safe | self.mines

    @property
    def premise_cells(self) -> frozenset[int]:
        """Return every cell mentioned by a premise.

        Returns:
            Union of premise cells.
        """
        return frozenset().union(*(p.cells for p in self.premises))


@dataclass(frozen=True, slots=True)
class Proof:
    """An ordered deduction sequence starting from a first click."""

    first_click: int
    steps: tuple[ProofStep, ...]

    @property
    def step_count(self) -> int:
        """Return the number of steps.

        Returns:
            Step count.
        """
        return len(self.steps)
