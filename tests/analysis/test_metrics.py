from __future__ import annotations

import pytest

from analysis import ProofEdge, build_proof_graph, proof_metrics
from solver import Constraint, Oracle, Proof, ProofStep, Rule, Solver, Source, Tier
from tests.fixtures import LINE, LINE_CLICK, ONE_TWO_ONE, ONE_TWO_ONE_CLICK


def _proof() -> tuple[Proof, tuple[int, ...]]:
    oracle = Oracle(ONE_TWO_ONE)
    result = Solver().solve(oracle.start(ONE_TWO_ONE_CLICK), oracle)
    return Proof(ONE_TWO_ONE_CLICK, result.steps), result.available


def test_graph_links_steps_through_known_cells() -> None:
    proof, _ = _proof()
    graph = build_proof_graph(proof, ONE_TWO_ONE.grid)
    assert [n.rule for n in graph.nodes] == ["Subset", "Subset", "Zero"]
    assert graph.nodes[2].inputs == (1,)
    # The Zero step on (2, 1) relies on cell 0, proven a mine by step 1.
    assert graph.edges == (ProofEdge(1, 2, (0,)),)


def test_metrics() -> None:
    proof, available = _proof()
    metrics = proof_metrics(proof, ONE_TWO_ONE.grid, available)
    assert metrics.steps_by_tier[Tier.T1] == 2
    assert metrics.steps_by_tier[Tier.T0] == 1
    assert metrics.steps_by_rule[Rule.SUBSET] == 2
    assert metrics.max_tier is Tier.T1
    assert metrics.deduction_count == 3
    assert metrics.proof_depth == 2
    assert metrics.mean_available_deductions == 1.5
    # Two Subset steps (T1) and depth 2: raw 2 + 0.25 * 2 = 2.5, in the T1
    # band: 100 + 100 * 2.5 / 52.5.
    assert metrics.raw_score == 2.5
    assert metrics.score == pytest.approx(100 + 100 * 2.5 / 52.5)


def test_empty_proof_and_global_premises() -> None:
    empty = proof_metrics(Proof(0, ()), LINE.grid)
    assert empty.max_tier is None
    assert empty.mean_available_deductions == 0.0
    assert empty.score == 0.0
    total = Constraint(frozenset({0}), 1, Source.global_count())
    step = ProofStep(Rule.GLOBAL, (total,), mines=frozenset({0}))
    graph = build_proof_graph(Proof(LINE_CLICK, (step,)), LINE.grid)
    assert graph.edges == ()


def test_score_stays_inside_its_tier_band() -> None:
    from types import MappingProxyType

    from analysis import ProofMetrics

    for tier in Tier:
        for steps in (0, 1, 10, 10_000):
            metrics = ProofMetrics(
                steps_by_tier=MappingProxyType({t: steps for t in Tier}),
                steps_by_rule=MappingProxyType({Rule.OVERLAP: steps}),
                max_tier=tier,
                deduction_count=steps,
                proof_depth=steps,
                mean_available_deductions=1.0,
            )
            assert 100 * tier <= metrics.score < 100 * (tier + 1)
