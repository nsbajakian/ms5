from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Grid:
    """Describe board geometry and own all cell-id arithmetic.

    A cell id is ``y * width + x``. Neighbor tuples are precomputed
    once per grid.

    A square grid's cells have up to eight neighbors. A hex grid
    (``hex``) lays out hexagons in rows, each odd row (counting from 0)
    shifted right by half a cell, so a cell has up to six neighbors: the
    two beside it and two in each row above and below.
    """

    width: int
    height: int
    hex: bool = False
    _neighbors: tuple[tuple[int, ...], ...] = field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        """Validate dimensions and precompute neighbors.

        Raises:
            ValueError: A dimension is smaller than one.
        """
        if self.width < 1 or self.height < 1:
            raise ValueError("Grid dimensions must be at least 1x1")

        neighbors: list[tuple[int, ...]] = []
        for cell in range(self.width * self.height):
            x, y = self.coords(cell)
            if self.hex:
                # The row above and below overlap columns x - 1 and x on
                # an even row, x and x + 1 on an odd one.
                left = x - 1 + y % 2
                around = [
                    (nx, ny) for ny in (y - 1, y + 1) for nx in (left, left + 1)
                ] + [(x - 1, y), (x + 1, y)]
            else:
                around = [
                    (nx, ny)
                    for ny in (y - 1, y, y + 1)
                    for nx in (x - 1, x, x + 1)
                    if (nx, ny) != (x, y)
                ]
            neighbors.append(
                tuple(
                    sorted(
                        ny * self.width + nx
                        for nx, ny in around
                        if self.contains(nx, ny)
                    )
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
        """Return the neighbors of a cell: up to eight, or six on a hex grid.

        Args:
            cell: Cell id.

        Returns:
            Neighbor cell ids in ascending order.
        """
        return self._neighbors[cell]
