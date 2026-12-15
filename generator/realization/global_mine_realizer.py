from __future__ import annotations

from solver.enumeration import (
    CountConstrainedEnumerator,
    UnsatisfiableConstraintSystemError,
)
from solver.models import ConstraintSystem


class UnrealizableMineCountError(RuntimeError):
    """Raised when no assignment satisfies the requested mine count."""

    pass


class GlobalMineRealizer:
    """Generate assignments that satisfy constraints and mine counts."""

    def __init__(
        self,
        constraints: ConstraintSystem,
        total_mines: int,
        protected_cells: frozenset[int] | None = None,
    ) -> None:
        """Initialize the realizer.

        Args:
            constraints: Constraint system to satisfy.
            total_mines: Required total mine count.
            protected_cells: Cells that may not contain mines.
        """
        self._enumerator = CountConstrainedEnumerator(
            constraints, total_mines, protected_cells
        )

    def realize(self) -> dict[int, bool]:
        """Generate a satisfying assignment.

        Returns:
            Assignment satisfying all constraints.

        Raises:
            UnrealizableMineCountError:
                No valid assignment exists.
        """
        try:
            return self._enumerator.realize()
        except UnsatisfiableConstraintSystemError as exc:
            raise UnrealizableMineCountError(str(exc)) from exc

    def all_models(self) -> list[dict[int, bool]]:
        """Enumerate all realizable assignments.

        Returns:
            Realizable assignments.
        """
        return self._enumerator.all_models()

    def model_count(self) -> int:
        """Count realizable assignments.

        Returns:
            Number of realizable assignments.
        """
        return self._enumerator.model_count()
