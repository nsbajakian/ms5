"""Telling a losing click that looks like a slip of the hand."""

from __future__ import annotations

from board import Grid
from game.misclick import FAST_SECONDS, Misclick, edge_neighbors

GRID = Grid(4, 4)


def at(x: int, y: int) -> int:
    return GRID.cell(x, y)


def test_a_click_near_the_center_has_no_edge_neighbors() -> None:
    assert edge_neighbors(GRID, at(1, 1), (0.5, 0.5)) == frozenset()


def test_a_click_near_one_edge_points_across_it() -> None:
    assert edge_neighbors(GRID, at(1, 1), (0.1, 0.5)) == {at(0, 1)}
    assert edge_neighbors(GRID, at(1, 1), (0.5, 0.9)) == {at(1, 2)}


def test_a_click_near_a_corner_points_across_both_edges_and_the_corner() -> None:
    assert edge_neighbors(GRID, at(1, 1), (0.9, 0.1)) == {
        at(2, 1),
        at(1, 0),
        at(2, 0),
    }


def test_neighbors_off_the_board_are_left_out() -> None:
    assert edge_neighbors(GRID, at(0, 0), (0.1, 0.1)) == frozenset()


def test_a_slow_click_away_from_safe_cells_is_no_misclick() -> None:
    assert Misclick.find(GRID, at(1, 1), (), None) is None
    assert Misclick.find(GRID, at(1, 1), (), FAST_SECONDS) is None


def test_the_question_names_every_reason() -> None:
    edge = Misclick.find(GRID, at(1, 1), {at(2, 1)}, 3.0)
    assert edge is not None and edge.gap is None
    assert "edge of" in edge.question() and "after your" not in edge.question()
    fast = Misclick.find(GRID, at(1, 1), (), 0.05)
    assert fast is not None and "0.05 s after your previous move" in fast.question()
    both = Misclick.find(GRID, at(1, 1), {at(2, 1)}, 0.05)
    assert both is not None and "; and it came " in both.question()
