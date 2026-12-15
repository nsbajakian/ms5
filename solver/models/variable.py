from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, order=True)
class Variable:
    """Represent a solver variable by integer identifier.

    Instances of Variables are immutable, hashable and orderable.
    """

    id: int

    def __post_init__(self) -> None:
        """Validate the variable identifier.

        Raises:
            ValueError: If the identifier is negative.
        """
        if self.id < 0:
            raise ValueError("Variable id must be non-negative")
