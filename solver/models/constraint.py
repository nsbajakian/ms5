from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Constraint:
    """Represent an exact mine-count constraint.

    A constraint states that exactly ``total`` variables in the
    variable set are mines.
    """

    variables: frozenset[int]
    total: int

    def __post_init__(self) -> None:
        """Validate constraint invariants.

        Raises:
            ValueError: If the total is negative or exceeds the
                number of variables.
        """
        size = len(self.variables)

        if self.total < 0:
            raise ValueError("Constraint total cannot be negative")

        if self.total > size:
            raise ValueError("Constraint total cannot exceed variable count")

    @property
    def size(self) -> int:
        """Return the number of variables in the constraint.

        Returns:
            Number of constrained variables.
        """
        return len(self.variables)

    def is_satisfied(self, assignment: dict[int, bool]) -> bool:
        """Determine whether an assignment satisfies the constraint.

        Args:
            assignment: Mapping of variable IDs to mine values.

        Returns:
            True if the assignment satisfies the constraint;
            otherwise False.

        Raises:
            KeyError: If one or more constrained variables are
                missing from the assignment.
        """
        if not self.variables <= assignment.keys():
            missing = self.variables - assignment.keys()

            raise KeyError(f"Missing assignments for variables: {sorted(missing)}")

        mine_count = sum(1 for variable in self.variables if assignment[variable])

        return mine_count == self.total

    def normalized(self) -> Constraint:
        """Return a normalized form of the constraint.

        Returns:
            An equivalent normalized constraint.
        """
        return self
