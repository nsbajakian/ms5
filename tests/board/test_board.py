from __future__ import annotations

import pytest
from hypothesis import given

from board import Board, Grid, OpeningPolicy, protected_cells
from tests.strategies import boards


def test_grid_rejects_empty_dimensions() -> None:
    with pytest.raises(ValueError):
        Grid(0, 3)
    with pytest.raises(ValueError):
        Grid(3, 0)


def test_grid_coordinates_round_trip() -> None:
    grid = Grid(4, 3)
    assert grid.size == 12
    assert list(grid.cells()) == list(range(12))
    assert grid.cell(3, 2) == 11
    assert grid.coords(11) == (3, 2)
    assert grid.contains(3, 2)
    assert not grid.contains(4, 0)
    assert not grid.contains(0, -1)


def test_grid_rejects_off_grid_conversions() -> None:
    grid = Grid(2, 2)
    with pytest.raises(ValueError):
        grid.cell(2, 0)
    with pytest.raises(ValueError):
        grid.coords(4)
    with pytest.raises(ValueError):
        grid.coords(-1)


def test_grid_neighbors() -> None:
    grid = Grid(3, 3)
    assert grid.neighbors(4) == (0, 1, 2, 3, 5, 6, 7, 8)
    assert grid.neighbors(0) == (1, 3, 4)
    assert Grid(1, 1).neighbors(0) == ()


def test_board_clues() -> None:
    board = Board(Grid(3, 2), frozenset({0, 5}))
    assert board.mine_count == 2
    assert board.is_mine(0)
    assert not board.is_mine(1)
    assert [board.clue(c) for c in range(6)] == [0, 2, 1, 1, 2, 0]


def test_board_rejects_mines_off_grid() -> None:
    with pytest.raises(ValueError):
        Board(Grid(2, 2), frozenset({4}))


@given(boards())
def test_clue_counts_adjacent_mines(board: Board) -> None:
    grid = board.grid
    for cell in grid.cells():
        x, y = grid.coords(cell)
        expected = sum(
            1
            for dy in (-1, 0, 1)
            for dx in (-1, 0, 1)
            if (dx, dy) != (0, 0)
            and grid.contains(x + dx, y + dy)
            and board.is_mine(grid.cell(x + dx, y + dy))
        )
        assert board.clue(cell) == expected


def test_protected_cells() -> None:
    grid = Grid(3, 3)
    assert protected_cells(grid, 0, OpeningPolicy.SAFE_CELL) == {0}
    assert protected_cells(grid, 0, OpeningPolicy.OPENING) == {0, 1, 3, 4}


def test_hex_grid_neighbors() -> None:
    # Odd rows sit half a cell to the right.
    grid = Grid(4, 3, hex=True)
    assert grid.hex and grid != Grid(4, 3)
    # An inner cell of an even row and of an odd row: six neighbors.
    assert grid.neighbors(grid.cell(1, 2)) == tuple(
        sorted(grid.cell(x, y) for x, y in [(0, 1), (1, 1), (0, 2), (2, 2)])
    )
    assert grid.neighbors(grid.cell(1, 1)) == tuple(
        sorted(
            grid.cell(x, y) for x, y in [(1, 0), (2, 0), (0, 1), (2, 1), (1, 2), (2, 2)]
        )
    )
    assert grid.neighbors(0) == (1, 4)
    assert grid.neighbors(grid.cell(3, 1)) == tuple(
        sorted(grid.cell(x, y) for x, y in [(3, 0), (2, 1), (3, 2)])
    )


@given(boards(hex=True))
def test_hex_neighbors_are_symmetric(board: Board) -> None:
    grid = board.grid
    for cell in grid.cells():
        assert len(grid.neighbors(cell)) <= 6
        for other in grid.neighbors(cell):
            assert cell in grid.neighbors(other)
