from __future__ import annotations

from itertools import product

from solver.models import ConstraintSystem


class UnsatisfiableConstraintSystemError(RuntimeError):
    """Raised when no satisfying models exist."""


class ModelEnumerator:
    """Own exact model enumeration for the solver subsystem."""

    def __init__(self, constraints: ConstraintSystem) -> None:
        """Initialize the enumerator.

        Args:
            constraints: Constraint system to enumerate.
        """
        self._constraints = constraints

    def all_models(self) -> list[dict[int, bool]]:
        """Enumerate satisfying assignments.

        Returns:
            List of satisfying assignments.
        """
        variables = sorted(self._constraints.variable_ids())

        if not variables:
            return [{}]

        models: list[dict[int, bool]] = []

        for values in product((False, True), repeat=len(variables)):
            assignment = dict(zip(variables, values, strict=True))

            if self._satisfies_all(assignment):
                models.append(assignment)

        return models

    def model_count(self) -> int:
        """Count satisfying models.

        Returns:
            Number of satisfying assignments.
        """
        return len(self.all_models())

    def realize(self) -> dict[int, bool]:
        """Generate a satisfying assignment.

        Returns:
            Satisfying assignment.

        Raises:
            UnsatisfiableConstraintSystemError:
                No satisfying assignment exists.
        """
        models = self.all_models()

        if not models:
            raise UnsatisfiableConstraintSystemError(
                "Constraint system has no satisfying model"
            )

        return models[0]

    def _satisfies_all(self, assignment: dict[int, bool]) -> bool:
        """Determine whether an assignment satisfies all constraints.

        Args:
            assignment: Assignment to validate.

        Returns:
            True if every constraint is satisfied.
        """
        return all(
            constraint.is_satisfied(assignment)
            for constraint in self._constraints.constraints
        )
