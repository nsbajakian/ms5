from __future__ import annotations

from solver.models import ConstraintSystem

from .global_mine_realizer import GlobalMineRealizer


class IncrementalGlobalMineRealizer:
    """Perform mine-count realization using reusable state."""

    def __init__(
        self,
        constraints: ConstraintSystem,
        total_mines: int,
        protected_cells: frozenset[int] | None = None,
    ) -> None:
        """Initialize the incremental realizer.

        Args:
            constraints: Constraint system.
            total_mines: Required mine count.
            protected_cells: Protected cells.
        """
        self._constraints = constraints
        self._total_mines = total_mines
        self._protected_cells = protected_cells

        self._realizer = GlobalMineRealizer(
            constraints, total_mines, protected_cells=protected_cells
        )

    def update_constraints(self, constraints: ConstraintSystem) -> None:
        """Update realization constraints.

        Args:
            constraints: Updated constraint system.
        """
        if constraints == self._constraints:
            return

        self._constraints = constraints

        self._realizer = GlobalMineRealizer(
            constraints, self._total_mines, protected_cells=self._protected_cells
        )

    def realize(self) -> dict[int, bool]:
        """Generate a satisfying assignment.

        Returns:
            Realized assignment.
        """
        return self._realizer.realize()

    def model_count(self) -> int:
        """Count realizations.

        Returns:
            Model count.
        """
        return self._realizer.model_count()

    def all_models(self) -> list[dict[int, bool]]:
        """Enumerate realizations.

        Returns:
            Realizable assignments.
        """
        return self._realizer.all_models()
