from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum


class ContradictionError(ValueError):
    """Raised when known facts contradict a constraint."""


class SourceKind(StrEnum):
    """Identify where a constraint came from."""

    CLUE = "clue"
    GLOBAL = "global"


@dataclass(frozen=True, slots=True, order=True)
class Source:
    """Record the provenance of a constraint."""

    kind: SourceKind
    cell: int = -1

    @classmethod
    def clue(cls, cell: int) -> Source:
        """Build the source for a revealed cell's clue.

        Args:
            cell: Revealed cell id.

        Returns:
            Clue source.
        """
        return cls(SourceKind.CLUE, cell)

    @classmethod
    def global_count(cls) -> Source:
        """Build the source for the global mine count.

        Returns:
            Global-count source.
        """
        return cls(SourceKind.GLOBAL)


@dataclass(frozen=True, slots=True)
class Constraint:
    """State that exactly ``mines`` of ``cells`` are mines."""

    cells: frozenset[int]
    mines: int
    source: Source

    def __post_init__(self) -> None:
        """Validate the mine total.

        Raises:
            ContradictionError: The total is negative or exceeds the
                number of cells.
        """
        if not 0 <= self.mines <= len(self.cells):
            raise ContradictionError(
                f"{self.mines} mines cannot fit in {len(self.cells)} cells"
            )

    @property
    def size(self) -> int:
        """Return the number of constrained cells.

        Returns:
            Cell count.
        """
        return len(self.cells)

    @property
    def key(self) -> tuple[frozenset[int], int]:
        """Return the provenance-free identity of the constraint.

        Returns:
            ``(cells, mines)``.
        """
        return self.cells, self.mines

    def reduce(
        self, known_safe: Iterable[int], known_mines: Iterable[int]
    ) -> Constraint:
        """Remove known cells, adjusting the total for known mines.

        Args:
            known_safe: Cells known to be safe.
            known_mines: Cells known to be mines.

        Returns:
            Equivalent constraint over the remaining cells.

        Raises:
            ContradictionError: The known facts contradict the
                constraint.
        """
        mines_inside = self.cells.intersection(known_mines)
        remaining = self.cells.difference(known_safe, mines_inside)
        return Constraint(remaining, self.mines - len(mines_inside), self.source)

    def is_satisfied(self, assignment: dict[int, bool]) -> bool:
        """Determine whether a complete assignment satisfies the constraint.

        Args:
            assignment: Mine value for every constrained cell.

        Returns:
            True when exactly ``mines`` cells are mines.
        """
        return sum(assignment[cell] for cell in self.cells) == self.mines
