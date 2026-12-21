"""Shared Hypothesis strategies and brute-force oracles for tests."""

from __future__ import annotations

from collections.abc import Iterator
from itertools import product

from hypothesis import strategies as st

from board import Board, Grid
from solver import Constraint, Source


@st.composite
def boards(
    draw: st.DrawFn,
    max_width: int = 6,
    max_height: int = 6,
    max_density: float = 0.4,
    hex: bool = False,
) -> Board:
    """Draw a random small board, square or (with ``hex``) of hexagons."""
    width = draw(st.integers(1, max_width))
    height = draw(st.integers(1, max_height))
    grid = Grid(width, height, hex)
    limit = int(grid.size * max_density)
    mines = draw(st.sets(st.integers(0, grid.size - 1), max_size=limit))
    return Board(grid, frozenset(mines))


@st.composite
def constraint_systems(
    draw: st.DrawFn, max_cells: int = 8, max_constraints: int = 5
) -> tuple[Constraint, ...]:
    """Draw a satisfiable constraint system derived from a hidden assignment."""
    cells = list(range(draw(st.integers(1, max_cells))))
    hidden = {cell: draw(st.booleans()) for cell in cells}
    count = draw(st.integers(1, max_constraints))
    result: list[Constraint] = []
    for index in range(count):
        chosen = draw(st.sets(st.sampled_from(cells), min_size=1))
        mines = sum(hidden[c] for c in chosen)
        result.append(Constraint(frozenset(chosen), mines, Source.clue(index)))
    return tuple(result)


def brute_force_models(
    constraints: tuple[Constraint, ...],
) -> Iterator[dict[int, bool]]:
    """Yield every assignment of the constraints' cells satisfying all of them."""
    cells = sorted(set().union(*(c.cells for c in constraints)))
    for values in product((False, True), repeat=len(cells)):
        assignment = dict(zip(cells, values, strict=True))
        if all(c.is_satisfied(assignment) for c in constraints):
            yield assignment
