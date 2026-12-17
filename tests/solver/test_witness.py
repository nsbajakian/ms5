"""Layout search: checked against brute force on small boards."""

from __future__ import annotations

from itertools import combinations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from board import Board, Grid
from solver import KnowledgeState, Oracle
from solver.witness import Witness, WitnessStatus, consistent, find_layout
from tests.fixtures import COIN, COIN_CLICK, ONE_TWO_ONE, ONE_TWO_ONE_CLICK
from tests.strategies import boards


def some_layout(state: KnowledgeState, cell: int, mine: bool) -> bool:
    unknown = sorted(state.unknown)
    rest = state.total_mines - len(state.mines)
    for chosen in combinations(unknown, rest):
        layout = state.mines | frozenset(chosen)
        if (cell in layout) == mine and consistent(state, layout):
            return True
    return False


@st.composite
def positions(draw: st.DrawFn) -> KnowledgeState:
    board = draw(boards(max_width=4, max_height=4, max_density=0.5))
    safe = [c for c in board.grid.cells() if not board.is_mine(c)]
    opened = draw(st.sets(st.sampled_from(safe), max_size=len(safe))) if safe else set()
    empty = KnowledgeState(board.grid, board.mine_count)
    return empty.with_revealed({c: board.clue(c) for c in opened})


@settings(max_examples=150, deadline=None)
@given(positions(), st.data())
def test_layouts_match_brute_force(state: KnowledgeState, data: st.DataObject) -> None:
    if not state.unknown:
        return
    cell = data.draw(st.sampled_from(sorted(state.unknown)))
    for mine in (False, True):
        result = find_layout(state, cell, mine)
        expected = some_layout(state, cell, mine)
        assert (result.status is WitnessStatus.FOUND) == expected
        if expected:
            assert result.mines is not None
            assert consistent(state, result.mines)
            assert (cell in result.mines) == mine
        else:
            assert result == Witness(WitnessStatus.IMPOSSIBLE)


def test_both_layouts_exist_for_a_real_guess() -> None:
    state = Oracle(COIN).start(COIN_CLICK)
    for cell in (0, 1, 2):
        for mine in (False, True):
            found = find_layout(state, cell, mine)
            assert found.status is WitnessStatus.FOUND


def test_a_decided_cell_has_only_one_side() -> None:
    state = Oracle(ONE_TWO_ONE).start(ONE_TWO_ONE_CLICK)
    assert find_layout(state, 1, False).mines == {0, 2}
    assert find_layout(state, 1, True).status is WitnessStatus.IMPOSSIBLE


def test_the_mine_count_decides_interior_cells() -> None:
    # Cell 0 shows 0, so cell 1 is safe; one mine is somewhere in 2..4.
    board = Board(Grid(5, 1), frozenset({4}))
    state = KnowledgeState(board.grid, 1).with_revealed({0: 0})
    with_mine = find_layout(state, 3, True)
    assert with_mine.mines == {3}
    without = find_layout(state, 3, False)
    assert without.mines is not None and 3 not in without.mines
    assert len(without.mines) == 1


def test_region_counts_are_combined_to_fit_the_total() -> None:
    # 1 0 0 0 1 on the top row of a 5x2 board, with the bottom row hidden:
    # each end region could hold 1 mine; three mines must go somewhere.
    board = Board(Grid(5, 2), frozenset({5, 9, 7}))
    opened = {0: board.clue(0), 4: board.clue(4)}
    state = KnowledgeState(board.grid, 3).with_revealed(opened)
    found = find_layout(state, 7, True)
    assert found.status is WitnessStatus.FOUND
    assert found.mines is not None and consistent(state, found.mines)


def test_a_region_takes_another_count_when_the_first_does_not_fit() -> None:
    # Clues at 1 and 3 share cell 2: one mine there, or two at 0 and 4.
    # With cell 5 safe and two mines in all, only the second fits.
    state = KnowledgeState(Grid(6, 1), 2).with_revealed({1: 1, 3: 1})
    assert find_layout(state, 5, False).mines == {0, 4}
    assert find_layout(state, 5, True).mines == {2, 5}


def test_counts_that_cannot_fit_are_impossible() -> None:
    # Two separate clues each need exactly one mine, but the total is 1.
    grid = Grid(5, 1)
    state = KnowledgeState(grid, 1).with_revealed({0: 1, 4: 1})
    assert find_layout(state, 1, True).status is WitnessStatus.IMPOSSIBLE
    assert find_layout(state, 2, False).status is WitnessStatus.IMPOSSIBLE


def test_the_budget_bounds_the_search() -> None:
    state = Oracle(COIN).start(COIN_CLICK)
    assert find_layout(state, 0, True, budget=1) == Witness(WitnessStatus.GAVE_UP)


def test_only_unknown_cells_can_be_fixed() -> None:
    state = Oracle(COIN).start(COIN_CLICK)
    with pytest.raises(ValueError):
        find_layout(state, COIN_CLICK, True)


def test_consistency_checks() -> None:
    state = Oracle(ONE_TWO_ONE).start(ONE_TWO_ONE_CLICK)
    assert consistent(state, frozenset({0, 2}))
    assert not consistent(state, frozenset({0}))
    assert not consistent(state, frozenset({0, 1}))
    assert not consistent(state, frozenset({0, 3}))
    known = state.with_mines({0})
    assert not consistent(known, frozenset({1, 2}))
