from __future__ import annotations

from solver.models import ConstraintSystem

from .proof_realizer import ProofRealizer


class IncrementalProofRealizer:
    """Perform proof realization using reusable state."""

    def __init__(self, constraints: ConstraintSystem) -> None:
        """Initialize the incremental realizer.

        Args:
            constraints: Initial constraint system.
        """
        self._constraints = constraints
        self._realizer = ProofRealizer(constraints)

    def update_constraints(self, constraints: ConstraintSystem) -> None:
        """Update realization constraints.

        Args:
            constraints: Updated constraint system.
        """
        if constraints == self._constraints:
            return

        self._constraints = constraints
        self._realizer = ProofRealizer(constraints)

    def realize(self) -> dict[int, bool]:
        """Generate a satisfying assignment.

        Returns:
            Realized assignment.
        """
        return self._realizer.realize()

    def model_count(self) -> int:
        """Count realizations.

        Returns:
            Number of realizations.
        """
        return self._realizer.model_count()

    def all_models(self) -> list[dict[int, bool]]:
        """Enumerate realizations.

        Returns:
            Realizable assignments.
        """
        return self._realizer.all_models()
