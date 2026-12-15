from __future__ import annotations

from solver.enumeration import ModelEnumerator, UnsatisfiableConstraintSystemError
from solver.models import ConstraintSystem


class UnrealizableProofError(RuntimeError):
    """Raised when a proof cannot be realized."""


class ProofRealizer:
    """Realize proof constraints."""

    def __init__(self, constraints: ConstraintSystem) -> None:
        """Initialize the realizer.

        Args:
            constraints: Constraints to realize.
        """
        self._enumerator = ModelEnumerator(constraints)

    def realize(self) -> dict[int, bool]:
        """Generate an assignment.

        Returns:
            Realized assignment.

        Raises:
            UnrealizableProofError:
                No realization exists.
        """
        try:
            return self._enumerator.realize()
        except UnsatisfiableConstraintSystemError as exc:
            raise UnrealizableProofError(str(exc)) from exc

    def model_count(self) -> int:
        """Count realizations.

        Returns:
            Model count.
        """
        return self._enumerator.model_count()

    def all_models(self) -> list[dict[int, bool]]:
        """Enumerate realizations.

        Returns:
            Satisfying models.
        """
        return self._enumerator.all_models()
