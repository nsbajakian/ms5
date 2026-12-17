from __future__ import annotations

from itertools import combinations

from hypothesis import given, settings

from analysis import efficiency, minimum_clicks
from board import Board, Grid
from tests.strategies import boards


def _board(width: int, height: int, *mines: int) -> Board:
    return Board(Grid(width, height), frozenset(mines))


def _opened_by(board: Board, clicks: tuple[int, ...]) -> set[int]:
    grid = board.grid
    opened: set[int] = set()
    for click in clicks:
        stack = [click]
        while stack:
            cell = stack.pop()
            if cell in opened:
                continue
            opened.add(cell)
            if board.clue(cell) == 0:
                stack.extend(grid.neighbors(cell))
    return opened


def brute_force(board: Board) -> int:
    safe = [c for c in board.grid.cells() if not board.is_mine(c)]
    for size in range(len(safe) + 1):
        for clicks in combinations(safe, size):
            if _opened_by(board, clicks) == set(safe):
                return size
    raise AssertionError("unreachable: clicking every safe cell opens them all")


def test_an_empty_board_is_one_click() -> None:
    assert minimum_clicks(_board(5, 5)) == 1


def test_two_openings_and_a_lone_number() -> None:
    # Row of 7: mines at 2 and 4 leave cells 0 and 1, 3, and 5 and 6.
    # Cell 3 touches both mines, so no opening reaches it.
    board = _board(7, 1, 2, 4)
    assert minimum_clicks(board) == 3


def test_numbers_beside_an_opening_are_free() -> None:
    # A 4x4 board with one mine in a corner: one opening, no extras.
    assert minimum_clicks(_board(4, 4, 0)) == 1


def test_a_board_with_no_safe_cell() -> None:
    assert minimum_clicks(_board(2, 1, 0, 1)) == 0


def test_every_number_is_a_click_on_a_dense_board() -> None:
    # A checkerboard of mines: every safe cell has a mine neighbor.
    mines = [c for c in range(9) if c % 2 == 0]
    board = _board(3, 3, *mines)
    assert minimum_clicks(board) == 4


def test_efficiency() -> None:
    assert efficiency(10, 20) == 0.5
    assert efficiency(10, 0) is None


@settings(max_examples=150, deadline=None)
@given(boards(max_width=4, max_height=3, max_density=0.5))
def test_matches_brute_force(board: Board) -> None:
    assert minimum_clicks(board) == brute_force(board)
