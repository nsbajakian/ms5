from __future__ import annotations

import pytest

from board import Grid
from solver import (
    Constraint,
    ContradictionError,
    KnowledgeState,
    Oracle,
    Proof,
    ProofStep,
    Rule,
    Solver,
    SolveStatus,
    Source,
    Tier,
)
from solver.solve import _apply
from tests.fixtures import (
    COIN,
    COIN_CLICK,
    LINE,
    LINE_CLICK,
    ONE_TWO_ONE,
    ONE_TWO_ONE_CLICK,
)


def test_one_two_one_with_oracle() -> None:
    oracle = Oracle(ONE_TWO_ONE)
    result = Solver().solve(oracle.start(ONE_TWO_ONE_CLICK), oracle)
    assert result.solved
    assert result.status is SolveStatus.SOLVED
    assert [(s.rule, s.safe, s.mines) for s in result.steps] == [
        (Rule.SUBSET, frozenset(), {2}),
        (Rule.SUBSET, frozenset(), {0}),
        (Rule.ZERO, {1}, frozenset()),
    ]
    assert result.steps[-1].revealed == {1}
    assert result.available == (2, 1)
    assert result.state.mines == {0, 2}


def test_t0_only_solver_gets_stuck_on_one_two_one() -> None:
    oracle = Oracle(ONE_TWO_ONE)
    solver = Solver(max_tier=Tier.T0)
    assert solver.max_tier is Tier.T0
    result = solver.solve(oracle.start(ONE_TWO_ONE_CLICK), oracle)
    assert result.status is SolveStatus.STUCK
    assert result.steps == ()


def test_full_rule_on_line() -> None:
    oracle = Oracle(LINE)
    result = Solver().solve(oracle.start(LINE_CLICK), oracle)
    assert result.solved
    assert [s.rule for s in result.steps] == [Rule.FULL]


def test_coin_flip_is_stuck_at_every_tier() -> None:
    oracle = Oracle(COIN)
    state = oracle.start(COIN_CLICK)
    solver = Solver(max_tier=Tier.T3)
    assert solver.next_steps(state) == []
    assert solver.solve(state, oracle).status is SolveStatus.STUCK


def test_solving_without_oracle_marks_cells_safe() -> None:
    # Bottom row of ONE_TWO_ONE opened by hand; top row unknown.
    state = KnowledgeState(Grid(3, 2), 2, {3: 1, 4: 2, 5: 1})
    result = Solver().solve(state)
    assert result.solved
    assert result.state.mines == {0, 2}
    assert result.state.safe == {1}
    assert all(step.revealed == frozenset() for step in result.steps)


def test_already_known_conclusions_are_dropped() -> None:
    state = KnowledgeState(Grid(3, 1), 1, {0: 1}, mines=frozenset({1}))
    premise = Constraint(frozenset({1, 2}), 1, Source.clue(0))
    step = ProofStep(Rule.FULL, (premise,), mines=frozenset({1}))
    assert _apply(state, step, None) == (state, None)


def test_contradictions_surface() -> None:
    # Cell 0 says cell 1 is a mine; cell 2 says it is safe.
    state = KnowledgeState(Grid(4, 1), 1, {0: 1, 2: 0})
    with pytest.raises(ContradictionError):
        Solver().solve(state)


def test_proof_container() -> None:
    proof = Proof(0, ())
    assert proof.step_count == 0
    premise = Constraint(frozenset({1, 2}), 1, Source.clue(0))
    step = ProofStep(Rule.OVERLAP, (premise,), safe=frozenset({1}))
    assert step.premise_cells == {1, 2}
    assert step.conclusions == {1}
    with pytest.raises(ValueError):
        ProofStep(Rule.ZERO, ())
    with pytest.raises(ValueError):
        ProofStep(Rule.ZERO, (premise,))
    with pytest.raises(ValueError):
        ProofStep(Rule.ZERO, (premise,), safe=frozenset({1}), mines=frozenset({1}))


def test_solver_exposes_cache_and_resume_matches_fresh_solve() -> None:
    oracle = Oracle(ONE_TWO_ONE)
    solver = Solver()
    assert len(solver.cache) == 0
    fresh = solver.solve(oracle.start(ONE_TWO_ONE_CLICK), oracle)
    assert len(fresh.rounds) == 2
    for index in range(len(fresh.rounds)):
        resumed = solver.resume(fresh, index, oracle)
        assert resumed.steps == fresh.steps
        assert resumed.available == fresh.available


def test_region_and_global_tiers_on_a_coin_flip() -> None:
    # COIN with T2/T3 and a cap below the region size: nothing applies.
    oracle = Oracle(COIN)
    state = oracle.start(COIN_CLICK)
    assert Solver(Tier.T3, region_cap=2).next_steps(state) == []
