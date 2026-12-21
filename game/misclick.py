"""Tell when a losing click looks like a slip of the hand.

A losing click is suspect when it landed near the edge of its cell and
the neighbor across that edge (or corner) was proven safe by the open
numbers, or when it came very soon after the previous move. The player
is then asked whether it was a misclick; a yes is kept with the game's
record (``GameRecord.misclick``), and the losing move is then not
judged as a missed deduction. Asking is not an assist.
"""

from __future__ import annotations

import math
from collections.abc import Collection
from dataclasses import dataclass

from analysis import cell_name
from board import Grid

__all__ = ["EDGE", "FAST_SECONDS", "Misclick", "edge_neighbors"]

# Share of a cell's side, from each edge, that counts as near the edge.
EDGE = 0.25
# A click this soon after the previous move (on the game clock) is fast.
FAST_SECONDS = 0.15
# A hexagon's six edges, by the angle of their outward normal (y down,
# pointy-top cells), with the neighbor's offset on an even and an odd row.
_HEX_EDGES = (
    (0, (1, 0), (1, 0)),
    (60, (0, 1), (1, 1)),
    (120, (-1, 1), (0, 1)),
    (180, (-1, 0), (-1, 0)),
    (240, (-1, -1), (0, -1)),
    (300, (0, -1), (1, -1)),
)


def edge_neighbors(grid: Grid, cell: int, where: tuple[float, float]) -> frozenset[int]:
    """Find the neighbors a click near a cell's edge may have been meant for.

    A hex cell is a pointy-top hexagon in its box; a click is near an
    edge when it lies in the outer half of the way from the center to
    that edge, as on a square cell (``EDGE`` of the side from each edge).

    Args:
        grid: Board geometry.
        cell: The cell clicked.
        where: Where in the cell's box the click landed, each coordinate
            from 0 (left or top) to 1 (right or bottom).

    Returns:
        The neighbors across the near edges, and across the corner
        when the click was near two edges; empty for a click near the
        center.
    """
    if grid.hex:
        return _hex_edge_neighbors(grid, cell, where)
    fx, fy = where
    dx = -1 if fx < EDGE else 1 if fx > 1 - EDGE else 0
    dy = -1 if fy < EDGE else 1 if fy > 1 - EDGE else 0
    x, y = grid.coords(cell)
    steps = {(dx, 0), (0, dy), (dx, dy)} - {(0, 0)}
    return frozenset(
        grid.cell(x + sx, y + sy) for sx, sy in steps if grid.contains(x + sx, y + sy)
    )


def _hex_edge_neighbors(
    grid: Grid, cell: int, where: tuple[float, float]
) -> frozenset[int]:
    # The box is sqrt(3) wide and 2 high for a hexagon of radius 1, whose
    # edges are sqrt(3) / 2 from the center.
    fx, fy = where
    vx, vy = (fx - 0.5) * math.sqrt(3), (fy - 0.5) * 2
    inner = math.sqrt(3) / 2
    x, y = grid.coords(cell)
    found = set()
    for angle, even, odd in _HEX_EDGES:
        rad = math.radians(angle)
        if (vx * math.cos(rad) + vy * math.sin(rad)) / inner > 1 - 2 * EDGE:
            sx, sy = odd if y % 2 else even
            if grid.contains(x + sx, y + sy):
                found.add(grid.cell(x + sx, y + sy))
    return frozenset(found)


@dataclass(frozen=True, slots=True)
class Misclick:
    """Why a losing click looks like a misclick.

    Attributes:
        grid: Board geometry, for naming cells.
        cell: The cell clicked.
        safe: Proven-safe neighbors across the edge the click was near.
        gap: Seconds since the previous move when that was fast, else
            None.
    """

    grid: Grid
    cell: int
    safe: frozenset[int]
    gap: float | None

    @classmethod
    def find(
        cls, grid: Grid, cell: int, safe: Collection[int], gap: float | None
    ) -> Misclick | None:
        """Judge a losing click.

        Args:
            grid: Board geometry.
            cell: The cell clicked.
            safe: Proven-safe neighbors across the edge the click was
                near (empty when it was not near one).
            gap: Seconds since the previous move, or None for none.

        Returns:
            The reasons, or None when the click does not look like a
            misclick.
        """
        fast = gap if gap is not None and gap < FAST_SECONDS else None
        if not safe and fast is None:
            return None
        return cls(grid, cell, frozenset(safe), fast)

    def question(self) -> str:
        """Ask whether the click was a misclick, saying why it may be.

        Returns:
            The question.
        """
        reasons = []
        if self.safe:
            names = " or ".join(cell_name(self.grid, c) for c in sorted(self.safe))
            reasons.append(
                f"it landed at the edge of {cell_name(self.grid, self.cell)}, "
                f"next to {names}, which the open numbers prove safe"
            )
        if self.gap is not None:
            reasons.append(f"it came {self.gap:.2f} s after your previous move")
        return (
            f"That click looks like a misclick: {'; and '.join(reasons)}.\n\n"
            "Was it a misclick? The loss counts either way; a misclick is "
            "kept with the game and not judged as a missed deduction."
        )
