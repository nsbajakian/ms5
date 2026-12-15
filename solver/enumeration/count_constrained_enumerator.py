from __future__ import annotations

from solver.enumeration.enumerator import ModelEnumerator
from solver.models import ConstraintSystem


class CountConstrainedEnumerator(ModelEnumerator):
    """Enumerate models with an exact global mine count."""

    def __init__(
        self,
        constraints: ConstraintSystem,
        total_mines: int,
        protected_cells: frozenset[int] | None = None,
    ) -> None:
        """Initialize the enumerator.

        Args:
            constraints: Constraint system.
            total_mines: Required mine count.
            protected_cells: Cells that may not contain mines.
        """
        super().__init__(constraints)

        self._total_mines = total_mines
        self._protected_cells = protected_cells or frozenset()

    def all_models(self) -> list[dict[int, bool]]:
        """Enumerate satisfying models.

        Returns:
            Matching assignments.
        """
        return [model for model in super().all_models() if self._accept(model)]

    def _accept(self, model: dict[int, bool]) -> bool:
        """Determine whether a model satisfies count constraints.

        Args:
            model: Candidate assignment.

        Returns:
            True if the model is acceptable.
        """
        return sum(model.values()) == self._total_mines and not any(
            model.get(cell, False) for cell in self._protected_cells
        )
