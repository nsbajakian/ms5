from __future__ import annotations

from dataclasses import dataclass, field

from .grid import Grid


@dataclass(frozen=True, slots=True)
class Board:
    """Represent an immutable mine layout and its clues."""

    grid: Grid
    mines: frozenset[int]
    _clues: tuple[int, ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        """Validate the layout and compute clues.

        Raises:
            ValueError: A mine lies outside the grid.
        """
        if any(not 0 <= cell < self.grid.size for cell in self.mines):
            raise ValueError("Mine outside the grid")

        clues = tuple(
            sum(1 for n in self.grid.neighbors(cell) if n in self.mines)
            for cell in self.grid.cells()
        )
        object.__setattr__(self, "_clues", clues)

    @property
    def mine_count(self) -> int:
        """Return the number of mines.

        Returns:
            Mine count.
        """
        return len(self.mines)

    def is_mine(self, cell: int) -> bool:
        """Determine whether a cell holds a mine.

        Args:
            cell: Cell id.

        Returns:
            True for a mine.
        """
        return cell in self.mines

    def clue(self, cell: int) -> int:
        """Return the number of mines adjacent to a cell.

        Args:
            cell: Cell id.

        Returns:
            Adjacent mine count (also defined for mine cells).
        """
        return self._clues[cell]
