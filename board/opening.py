from __future__ import annotations

from enum import StrEnum

from .grid import Grid


class OpeningPolicy(StrEnum):
    """Define what the first click guarantees."""

    SAFE_CELL = "safe_cell"
    OPENING = "opening"


def protected_cells(
    grid: Grid, first_click: int, policy: OpeningPolicy
) -> frozenset[int]:
    """Return the cells that must not hold mines.

    Args:
        grid: Board geometry.
        first_click: Clicked cell id.
        policy: Opening policy.

    Returns:
        The clicked cell, plus its neighbours under ``OPENING``.
    """
    if policy is OpeningPolicy.OPENING:
        return frozenset((first_click, *grid.neighbors(first_click)))
    return frozenset((first_click,))
