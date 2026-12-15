from __future__ import annotations

from dataclasses import dataclass, field

from solver.models import ConstraintSystem


@dataclass(slots=True)
class ProofState:
    """Represent the current proof-construction state."""

    constraints: ConstraintSystem = field(default_factory=ConstraintSystem)
    frontier: frozenset[int] = field(default_factory=frozenset)
    forced_safe: frozenset[int] = field(default_factory=frozenset)
    forced_mines: frozenset[int] = field(default_factory=frozenset)
    unresolved: frozenset[int] = field(default_factory=frozenset)

    def add_safe(self, variable_id: int) -> ProofState:
        """Mark a variable as safe.

        Args:
            variable_id: Variable to mark safe.

        Returns:
            Updated proof state.
        """

        return ProofState(
            constraints=self.constraints,
            frontier=self.frontier,
            forced_safe=self.forced_safe | {variable_id},
            forced_mines=self.forced_mines,
            unresolved=self.unresolved - {variable_id},
        )

    def add_mine(self, variable_id: int) -> ProofState:
        """Mark a variable as a mine.

        Args:
            variable_id: Variable to mark as a mine.

        Returns:
            Updated proof state.
        """
        return ProofState(
            constraints=self.constraints,
            frontier=self.frontier,
            forced_safe=self.forced_safe,
            forced_mines=self.forced_mines | {variable_id},
            unresolved=self.unresolved - {variable_id},
        )
