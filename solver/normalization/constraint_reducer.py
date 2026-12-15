from __future__ import annotations

from solver.models import ConstraintSystem


class ConstraintReducer:
    """Perform canonical reduction of constraint systems."""

    def reduce(self, system: ConstraintSystem) -> ConstraintSystem:
        """Reduce a constraint system.

        Args:
            system: System to reduce.

        Returns:
            Canonicalized constraint system with duplicate
            constraints removed.
        """
        result = ConstraintSystem(system.constraints)
        result.normalize()
        return result
