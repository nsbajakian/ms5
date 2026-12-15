from __future__ import annotations

from fractions import Fraction

import pytest
from hypothesis import assume, given

from board import Board, Grid
from solver import (
    ContradictionError,
    KnowledgeState,
    ProbabilityEngine,
    ProbabilityStatus,
)
from tests.solver.test_enumeration import _global_brute_force, _view
from tests.strategies import boards


@given(boards(max_width=5, max_height=4, max_density=0.35))
def test_probabilities_match_brute_force(board: Board) -> None:
    state = _view(board)
    assume(state is not None and len(state.unknown) <= 16)
    assert state is not None
    result = ProbabilityEngine().analyze(state)
    total, mine_count = _global_brute_force(state)
    assert result.status is ProbabilityStatus.EXACT
    assert result.model_count == total
    assert set(result.mine_probability) == state.unknown
    for cell in state.unknown:
        assert result.mine_probability[cell] == Fraction(mine_count[cell], total)
    assert result.forced_safe == {c for c, n in mine_count.items() if n == 0}
    assert result.forced_mines == {c for c, n in mine_count.items() if n == total}
    # Expected mines across unknown cells equals the remaining mines.
    assert sum(result.mine_probability.values()) == state.remaining_mines


def test_coin_flip_and_entropy() -> None:
    # 1x3: middle opened showing 1, one mine: a perfect coin flip.
    state = KnowledgeState(Grid(3, 1), 1, {1: 1})
    result = ProbabilityEngine().analyze(state)
    assert result.probability(0) == 0.5
    assert result.entropy(0) == 1.0
    assert (result.region_count, result.largest_region) == (1, 2)
    solved = KnowledgeState(Grid(3, 1), 1, {1: 1, 2: 0})
    decided = ProbabilityEngine().analyze(solved)
    assert decided.probability(0) == 1.0
    assert decided.entropy(0) == 0.0


def test_regions_over_the_cap_are_unavailable() -> None:
    state = KnowledgeState(Grid(3, 1), 1, {1: 1})
    result = ProbabilityEngine(region_cap=1).analyze(state)
    assert result.status is ProbabilityStatus.UNAVAILABLE
    assert result.mine_probability == {}
    assert result.largest_region == 2


def test_inconsistent_state_raises() -> None:
    state = KnowledgeState(Grid(3, 1), 0, {1: 1})
    with pytest.raises(ContradictionError):
        ProbabilityEngine().analyze(state)
