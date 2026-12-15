from __future__ import annotations

import json
import math

import pytest

from analysis import (
    ProofEdge,
    ProofGraph,
    ProofGraphAnalyzer,
    ProofGraphMetrics,
    ProofNode,
    entropy,
)


def test_entropy() -> None:
    assert entropy(0.0) == 0.0
    assert entropy(1.0) == 0.0
    assert entropy(0.5) == 1.0
    assert math.isclose(entropy(0.25), 0.8112781244591328)
    with pytest.raises(ValueError):
        entropy(1.5)


def _node(
    i: int, inputs: tuple[int, ...] = (), outputs: tuple[int, ...] = ()
) -> ProofNode:
    return ProofNode(i, i, "Zero", inputs, outputs)


def test_node_and_edge_validation() -> None:
    with pytest.raises(ValueError):
        ProofNode(-1, -1, "Zero", (), ())
    with pytest.raises(ValueError):
        ProofNode(0, 1, "Zero", (), ())
    with pytest.raises(ValueError):
        ProofNode(0, 0, "Zero", (2, 1), ())
    with pytest.raises(ValueError):
        ProofNode(0, 0, "Zero", (), (2, 1))
    with pytest.raises(ValueError):
        ProofEdge(1, 1, (0,))
    with pytest.raises(ValueError):
        ProofEdge(0, 1, ())
    with pytest.raises(ValueError):
        ProofEdge(0, 1, (2, 1))


def test_graph_validation_and_serialization() -> None:
    with pytest.raises(ValueError):
        ProofGraph((_node(1),), ())
    with pytest.raises(ValueError):
        ProofGraph((_node(0), _node(1)), (ProofEdge(0, 1, (3,)), ProofEdge(0, 1, (4,))))
    graph = ProofGraph(
        (_node(0, (1,), (2,)), _node(1, (2,), (3,))), (ProofEdge(0, 1, (2,)),)
    )
    data = json.loads(graph.serialize())
    assert data["nodes"][1] == {"id": 1, "rule": "Zero", "inputs": [2], "outputs": [3]}
    assert data["edges"] == [{"source": 0, "target": 1, "shared_variables": [2]}]


def test_graph_metrics() -> None:
    analyzer = ProofGraphAnalyzer()
    assert analyzer.analyze(ProofGraph((), ())) == ProofGraphMetrics(0, 0, 0, 0, 0, 0)
    graph = ProofGraph(
        (_node(0), _node(1), _node(2), _node(3)),
        (ProofEdge(0, 2, (1,)), ProofEdge(1, 2, (1,)), ProofEdge(2, 3, (1,))),
    )
    assert analyzer.analyze(graph) == ProofGraphMetrics(
        proof_depth=3,
        longest_path=3,
        root_count=2,
        leaf_count=1,
        maximum_fan_in=2,
        maximum_fan_out=1,
    )
