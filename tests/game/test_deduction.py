from __future__ import annotations

import pytest

import game.deduction
from board import Board, Grid
from game.deduction import (
    describe_chain,
    describe_step,
    pattern_name,
    proof_chain,
)
from solver import Constraint, KnowledgeState, ProofStep, Rule, Solver, Source
from tests.fixtures import COIN, ONE_TWO_ONE

# 7x1 with mines at 1 and 5: clicking 3 opens 2, 3 and 4. Full finds both
# mines, then the mine count proves both ends safe.
STRIP = Board(Grid(7, 1), frozenset({1, 5}))


def state_of(board: Board, *opened: int) -> KnowledgeState:
    return KnowledgeState(
        board.grid, board.mine_count, {cell: board.clue(cell) for cell in opened}
    )


def test_a_chain_keeps_the_steps_a_cell_relies_on() -> None:
    # The 1-2-1 board after its first click: Subset finds the corner mine,
    # then the satisfied 1 proves the top middle cell safe.
    state = state_of(ONE_TWO_ONE, 3, 4, 5, 6, 7, 8)
    chain = proof_chain(state, (1,), Solver())
    assert chain is not None
    assert [step.rule for step in chain] == [Rule.SUBSET, Rule.ZERO]
    assert 1 in chain[-1].safe


def test_a_global_step_relies_on_every_earlier_mine() -> None:
    chain = proof_chain(state_of(STRIP, 2, 3, 4), (0,), Solver())
    assert chain is not None
    assert [step.rule for step in chain] == [Rule.FULL, Rule.FULL, Rule.GLOBAL]


def test_no_chain_when_the_solver_cannot_decide() -> None:
    assert proof_chain(state_of(COIN, 3), (0,), Solver()) is None


def test_the_account_names_rules_patterns_and_reduced_clues() -> None:
    state = state_of(ONE_TWO_ONE, 3, 4, 5, 6, 7, 8)
    chain = proof_chain(state, (1,), Solver())
    assert chain is not None
    text = describe_chain(chain, state.grid, state.revealed)
    lines = text.splitlines()
    assert lines[0] == "The proof takes 2 steps; its hardest rule is Subset (Lesson 3)."
    assert lines[1].startswith("1. Subset (")
    assert "the 1-2 pattern" in lines[1]
    assert lines[2].startswith("2. Zero (")
    assert "(1, 2) shows 1, with 1 mine already found around it" in lines[2]
    assert lines[2].endswith("(2, 1) is safe.")


def test_a_one_step_account(monkeypatch: pytest.MonkeyPatch) -> None:
    state = state_of(STRIP, 2, 3, 4)
    chain = proof_chain(state, (1,), Solver())
    assert chain is not None
    assert describe_chain(chain, state.grid, state.revealed).startswith(
        "The proof takes 1 step; its hardest rule is Full (Lesson 2)."
    )


def test_long_accounts_keep_the_last_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(game.deduction, "MAX_TOLD", 1)
    state = state_of(STRIP, 2, 3, 4)
    chain = proof_chain(state, (0,), Solver())
    assert chain is not None
    lines = describe_chain(chain, state.grid, state.revealed).splitlines()
    assert lines[1] == "(The first 2 steps are left out.)"
    assert lines[2].startswith("3. Global (")
    assert len(lines) == 3


def clue(cell: int, cells: set[int], mines: int) -> Constraint:
    return Constraint(frozenset(cells), mines, Source.clue(cell))


def test_pattern_names_need_two_side_by_side_clues() -> None:
    grid = Grid(5, 5)
    small = clue(5, {0, 1}, 1)
    beside = clue(6, {0, 1, 2}, 2)
    far = clue(8, {0, 1, 2}, 2)
    count = Constraint(frozenset({0, 1, 2}), 2, Source.global_count())
    subset = ProofStep(Rule.SUBSET, (small, beside), mines=frozenset({2}))
    assert pattern_name(subset, grid) == "the 1-2 pattern"
    overlap = ProofStep(Rule.OVERLAP, (beside, small), mines=frozenset({2}))
    assert pattern_name(overlap, grid) == "the 1-2 pattern"
    apart = ProofStep(Rule.SUBSET, (small, far), mines=frozenset({2}))
    assert pattern_name(apart, grid) is None
    counted = ProofStep(Rule.SUBSET, (small, count), mines=frozenset({2}))
    assert pattern_name(counted, grid) is None
    full = ProofStep(Rule.FULL, (clue(5, {0}, 1),), mines=frozenset({0}))
    assert pattern_name(full, grid) is None
    assert describe_step(full, grid, {5: 1}).startswith("Full (a full clue")


def test_on_a_hex_board_any_two_neighboring_clues_make_a_pattern() -> None:
    grid = Grid(5, 5, hex=True)
    # Cell 6 is (1, 1), on an odd row: (2, 0) is its upper-right neighbor,
    # (0, 0) is not a neighbor.
    small = clue(6, {0, 1}, 1)
    diagonal = clue(2, {0, 1, 3}, 2)
    apart = clue(0, {0, 1, 3}, 2)
    step = ProofStep(Rule.SUBSET, (small, diagonal), mines=frozenset({3}))
    assert pattern_name(step, grid) == "the 1-2 pattern"
    far = ProofStep(Rule.SUBSET, (small, apart), mines=frozenset({3}))
    assert pattern_name(far, grid) is None
