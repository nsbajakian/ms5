from __future__ import annotations

from analysis import (
    ProofEdge,
    ProofGraph,
    ProofNode,
    build_proof_graph,
    layout_proof_graph,
)
from analysis.graph_layout import _inversions
from generator import PRESETS, GenerationRequest, Generator, Level


def _graph(count: int, edges: list[tuple[int, int]]) -> ProofGraph:
    nodes = tuple(ProofNode(i, i, "Zero", (), ()) for i in range(count))
    return ProofGraph(nodes, tuple(ProofEdge(s, t, (0,)) for s, t in edges))


def test_empty_graph() -> None:
    layout = layout_proof_graph(ProofGraph((), ()), margin=10.0)
    assert (layout.nodes, layout.edges, layout.layer_count) == ((), (), 0)
    assert (layout.width, layout.height, layout.crossings) == (20.0, 20.0, 0)


def test_layers_are_longest_paths_and_long_edges_bend() -> None:
    # 0 -> 1 -> 2 and a long edge 0 -> 2; 3 is an isolated root.
    layout = layout_proof_graph(
        _graph(4, [(0, 1), (1, 2), (0, 2)]), layer_gap=10.0, node_gap=5.0, margin=0.0
    )
    assert [n.layer for n in layout.nodes] == [0, 1, 2, 0]
    assert layout.layer_count == 3
    long_edge = next(e for e in layout.edges if (e.source_id, e.target_id) == (0, 2))
    assert len(long_edge.points) == 3  # bends through a virtual point on layer 1
    assert [y for _, y in long_edge.points] == [0.0, 10.0, 20.0]
    short = next(e for e in layout.edges if (e.source_id, e.target_id) == (0, 1))
    assert len(short.points) == 2
    # Each layer is centered under the widest one.
    assert layout.width == 5.0
    assert {n.node_id: n.x for n in layout.nodes}[2] == 2.5


def test_sweeps_remove_an_avoidable_crossing() -> None:
    # Roots 0,1 feed 3,2 in crossed order: 0 -> 3 and 1 -> 2.
    graph = _graph(4, [(0, 3), (1, 2)])
    assert layout_proof_graph(graph, sweeps=0).crossings == 1
    layout = layout_proof_graph(graph)
    assert layout.crossings == 0
    xs = {n.node_id: n.x for n in layout.nodes}
    assert (xs[0] < xs[1]) == (xs[3] < xs[2])


def test_real_proofs_are_deterministic_and_untangled() -> None:
    preset = PRESETS[Level.EXPERT]
    click = (preset.height // 2) * preset.width + preset.width // 2
    request = GenerationRequest(
        preset.width, preset.height, preset.mines, click, preset.difficulty, seed=7
    )
    result = Generator().generate(request)
    graph = build_proof_graph(result.proof, result.board.grid)
    first = layout_proof_graph(graph)
    assert first == layout_proof_graph(graph)
    assert first.crossings < layout_proof_graph(graph, sweeps=0).crossings
    assert len(first.nodes) == len(graph.nodes)
    for node in first.nodes:
        assert 0 <= node.x <= first.width and 0 <= node.y <= first.height
    for edge in first.edges:
        ys = [y for _, y in edge.points]
        assert ys == sorted(ys) and len(set(ys)) == len(ys)


def test_inversions() -> None:
    assert _inversions([], 0) == 0
    assert _inversions([0, 1, 2], 3) == 0
    assert _inversions([2, 1, 0], 3) == 3
    assert _inversions([1, 1, 0], 2) == 2
