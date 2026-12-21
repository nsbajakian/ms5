"""Parity between the Numba FastSolver and the Python Solver.

CI also runs this module with NUMBA_DISABLE_JIT=1 to measure the
kernel's coverage (see tools/ci.py).
"""

from __future__ import annotations

import random

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from board import Board, Grid
from solver import Oracle, Rule, Solver, Tier
from solver.fast import FastSolver
from tests.strategies import boards

Summary = tuple[int, bool, tuple[int, ...], frozenset[int], frozenset[int]]


def python_summary(board: Board, click: int, tier: Tier, cap: int) -> Summary:
    oracle = Oracle(board)
    result = Solver(tier, region_cap=cap).solve(oracle.start(click), oracle)
    by_rule = tuple(sum(1 for step in result.steps if step.rule is r) for r in Rule)
    state = result.state
    return (
        len(state.revealed) + len(state.mines),
        result.solved,
        by_rule,
        state.unknown,
        state.frontier(),
    )


def fast_summary(board: Board, click: int, tier: Tier, cap: int) -> Summary:
    score = FastSolver(board.grid, tier, cap).score(board.mines, click)
    return (
        score.decided,
        score.solved,
        score.steps_by_rule,
        score.unknown,
        score.frontier,
    )


@given(
    boards(max_width=7, max_height=7, max_density=0.3),
    st.sampled_from(list(Tier)),
    st.integers(1, 40),
    st.randoms(use_true_random=False),
)
def test_parity_on_random_boards(
    board: Board, tier: Tier, cap: int, rng: random.Random
) -> None:
    safe = [c for c in board.grid.cells() if not board.is_mine(c)]
    assume(safe)
    click = rng.choice(safe)
    assert fast_summary(board, click, tier, cap) == python_summary(
        board, click, tier, cap
    )


@given(
    boards(max_width=7, max_height=7, max_density=0.3, hex=True),
    st.sampled_from(list(Tier)),
    st.integers(1, 40),
    st.randoms(use_true_random=False),
)
def test_parity_on_random_hex_boards(
    board: Board, tier: Tier, cap: int, rng: random.Random
) -> None:
    safe = [c for c in board.grid.cells() if not board.is_mine(c)]
    assume(safe)
    click = rng.choice(safe)
    assert fast_summary(board, click, tier, cap) == python_summary(
        board, click, tier, cap
    )


@pytest.mark.parametrize(
    ("width", "height", "mines", "seed", "hex"),
    [
        (16, 16, 40, 1, False),
        (16, 16, 40, 2, False),
        (30, 16, 99, 3, False),
        (30, 16, 99, 4, False),
        (16, 16, 48, 5, True),
        (30, 16, 99, 6, True),
    ],
)
def test_parity_on_full_size_layouts(
    width: int, height: int, mines: int, seed: int, hex: bool
) -> None:
    rng = random.Random(seed)
    grid = Grid(width, height, hex)
    click = grid.cell(width // 2, height // 2)
    protected = {click, *grid.neighbors(click)}
    layout = rng.sample([c for c in grid.cells() if c not in protected], mines)
    board = Board(grid, frozenset(layout))
    # A cap of 2 forces the over-cap path on every multi-cell region.
    for tier in Tier:
        for cap in (40, 2):
            assert fast_summary(board, click, tier, cap) == python_summary(
                board, click, tier, cap
            )


def test_global_count_fills_or_clears_pockets() -> None:
    # 5x1, opened cell 0 shows 1. With one mine the pocket (cells 2-4) is
    # safe; with four mines every unknown cell is a mine.
    grid = Grid(5, 1)
    for layout in ({1}, {1, 2, 3, 4}):
        board = Board(grid, frozenset(layout))
        expected = python_summary(board, 0, Tier.T3, 40)
        assert fast_summary(board, 0, Tier.T3, 40) == expected
        assert expected[1]


def test_global_count_cannot_split_a_coin_flip() -> None:
    # 2x2 with one mine, click opposite: every unknown cell touches the
    # clue, so T3 runs with no off-frontier cells and decides nothing.
    board = Board(Grid(2, 2), frozenset({0}))
    expected = python_summary(board, 3, Tier.T3, 40)
    assert fast_summary(board, 3, Tier.T3, 40) == expected
    assert not expected[1]


def test_score_views() -> None:
    grid = Grid(3, 3)
    board = Board(grid, frozenset({0, 2}))
    score = FastSolver(grid, Tier.T0).score(board.mines, 7)
    assert not score.solved
    assert score.unknown == {0, 1, 2}
    assert score.frontier == {0, 1, 2}
    assert score.steps_by_tier == (0, 0, 0, 0)
    assert score.steps_of(Rule.GLOBAL) == 0


def test_score_counts_steps_per_rule_and_tier() -> None:
    board = Board(Grid(5, 1), frozenset({1, 2, 3, 4}))
    score = FastSolver(board.grid, Tier.T3).score(board.mines, 0)
    # Full flags cell 1, then the mine count fills cells 2-4.
    assert score.steps_by_rule == (0, 1, 0, 0, 0, 1)
    assert score.steps_by_tier == (1, 0, 0, 1)
