from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Grid:
    """Describe board geometry and own all cell-id arithmetic.

    A cell id is ``y * width + x``. Neighbour tuples are precomputed
    once per grid.
    """

    width: int
    height: int
    _neighbors: tuple[tuple[int, ...], ...] = field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        """Validate dimensions and precompute neighbours.

        Raises:
            ValueError: A dimension is smaller than one.
        """
        if self.width < 1 or self.height < 1:
            raise ValueError("Grid dimensions must be at least 1x1")

        neighbors: list[tuple[int, ...]] = []
        for cell in range(self.width * self.height):
            x, y = self.coords(cell)
            neighbors.append(
                tuple(
                    ny * self.width + nx
                    for ny in range(max(0, y - 1), min(self.height, y + 2))
                    for nx in range(max(0, x - 1), min(self.width, x + 2))
                    if (nx, ny) != (x, y)
                )
            )
        object.__setattr__(self, "_neighbors", tuple(neighbors))

    @property
    def size(self) -> int:
        """Return the number of cells.

        Returns:
            Width times height.
        """
        return self.width * self.height

    def cells(self) -> range:
        """Return every cell id in ascending order.

        Returns:
            Range over all cell ids.
        """
        return range(self.size)

    def contains(self, x: int, y: int) -> bool:
        """Determine whether a coordinate lies on the grid.

        Args:
            x: Column.
            y: Row.

        Returns:
            True when the coordinate is on the grid.
        """
        return 0 <= x < self.width and 0 <= y < self.height

    def cell(self, x: int, y: int) -> int:
        """Convert a coordinate to a cell id.

        Args:
            x: Column.
            y: Row.

        Returns:
            Cell id.

        Raises:
            ValueError: The coordinate is off the grid.
        """
        if not self.contains(x, y):
            raise ValueError(f"Coordinate ({x}, {y}) is off the grid")
        return y * self.width + x

    def coords(self, cell: int) -> tuple[int, int]:
        """Convert a cell id to a coordinate.

        Args:
            cell: Cell id.

        Returns:
            ``(x, y)`` coordinate.

        Raises:
            ValueError: The cell id is out of range.
        """
        if not 0 <= cell < self.width * self.height:
            raise ValueError(f"Cell {cell} is out of range")
        return cell % self.width, cell // self.width

    def neighbors(self, cell: int) -> tuple[int, ...]:
        """Return the up-to-eight neighbours of a cell.

        Args:
            cell: Cell id.

        Returns:
            Neighbour cell ids in ascending order.
        """
        return self._neighbors[cell]
