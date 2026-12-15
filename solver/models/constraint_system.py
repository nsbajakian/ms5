from __future__ import annotations

from collections.abc import Iterable

from .constraint import Constraint


class ConstraintSystem:
    """Store and manipulate a collection of constraints.

    Provides normalization, canonicalization, variable tracking,
    and immutable constraint access.
    """

    def __init__(self, constraints: Iterable[Constraint] | None = None) -> None:
        """Initialize the constraint system.

        Args:
            constraints: Optional iterable of constraints to add.
        """
        self._constraints: list[Constraint] = []

        if constraints:
            self._constraints.extend(constraints)

    @property
    def constraints(self) -> tuple[Constraint, ...]:
        """Return the constraints in immutable form.

        Returns:
            Tuple containing all constraints.
        """
        return tuple(self._constraints)

    def add_constraint(self, constraint: Constraint) -> None:
        """Add a constraint to the system.

        Args:
            constraint: Constraint to add.
        """
        self._constraints.append(constraint)

    def variable_ids(self) -> frozenset[int]:
        """Return all variable IDs referenced by the system.

        Returns:
            Frozen set of variable IDs.
        """
        result: set[int] = set()

        for constraint in self._constraints:
            result.update(constraint.variables)

        return frozenset(result)

    def normalize(self) -> None:
        """Remove duplicates and establish canonical ordering."""
        unique: dict[tuple[frozenset[int], int], Constraint] = {}

        for constraint in self._constraints:
            key = (constraint.variables, constraint.total)

            unique[key] = constraint

        self._constraints = sorted(
            unique.values(), key=lambda c: (tuple(sorted(c.variables)), c.total)
        )

    def __eq__(self, other: object) -> bool:
        """Compare two constraint systems for equality.

        Args:
            other: Object to compare against.

        Returns:
            True if the systems are equal.

        Raises:
            NotImplementedError: Never raised directly. Python may
                return NotImplemented for unsupported comparisons.
        """
        if not isinstance(other, ConstraintSystem):
            return NotImplemented

        return self.constraints == other.constraints

    def canonicalized(self) -> ConstraintSystem:
        """Create a normalized copy of the system.

        Returns:
            Canonicalized copy of the constraint system.
        """
        result = ConstraintSystem(self._constraints)
        result.normalize()
        return result

    @property
    def constraint_count(self) -> int:
        """Return the number of constraints.

        Returns:
            Total constraint count.
        """
        return len(self._constraints)
