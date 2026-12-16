"""Layered (Sugiyama-style) layout of a proof dependency graph.

Pure and deterministic: the same graph always gets the same picture.

1. Layers: a node's layer is the longest path to it from a root. Edges
   always go from a lower node id to a higher one, so ascending id order
   is a topological order.
2. Edges spanning several layers get one virtual point per layer they
   cross, so they can bend around nodes and take part in ordering.
3. Ordering: alternating downward and upward barycentre sweeps. The
   ordering with the fewest crossings seen is kept.
4. Coordinates: each layer is centred; an edge's polyline runs through
   its virtual points.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

from .proof_graph import ProofGraph

Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class NodePlacement:
    """Where one proof step is drawn."""

    node_id: int
    layer: int
    order: int
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class EdgePath:
    """The polyline drawn for one dependency, source first."""

    source_id: int
    target_id: int
    points: tuple[Point, ...]


@dataclass(frozen=True, slots=True)
class GraphLayout:
    """A complete drawing of a proof graph."""

    nodes: tuple[NodePlacement, ...]
    edges: tuple[EdgePath, ...]
    width: float
    height: float
    layer_count: int
    crossings: int


def layout_proof_graph(
    graph: ProofGraph,
    *,
    layer_gap: float = 70.0,
    node_gap: float = 36.0,
    margin: float = 24.0,
    sweeps: int = 4,
) -> GraphLayout:
    """Lay out a proof graph top-down in layers.

    Args:
        graph: Proof dependency graph.
        layer_gap: Vertical distance between layers.
        node_gap: Horizontal distance between neighbours in a layer.
        margin: Space around the drawing.
        sweeps: Down-and-up barycentre sweep pairs.

    Returns:
        Node positions and edge polylines.
    """
    count = len(graph.nodes)
    preds: list[list[int]] = [[] for _ in range(count)]
    for edge in graph.edges:
        preds[edge.target_id].append(edge.source_id)
    layer_of = [0] * count
    for node in range(count):
        layer_of[node] = max((layer_of[p] + 1 for p in preds[node]), default=0)

    # Vertices: real nodes 0..count-1, then virtual points.
    vlayer = list(layer_of)
    up: list[list[int]] = [[] for _ in range(count)]
    down: list[list[int]] = [[] for _ in range(count)]
    paths: list[tuple[int, int, list[int]]] = []
    for edge in sorted(graph.edges, key=lambda e: (e.source_id, e.target_id)):
        source, target = edge.source_id, edge.target_id
        path = [source]
        for layer in range(layer_of[source] + 1, layer_of[target]):
            vertex = len(vlayer)
            vlayer.append(layer)
            up.append([])
            down.append([])
            path.append(vertex)
        path.append(target)
        for upper, lower in pairwise(path):
            down[upper].append(lower)
            up[lower].append(upper)
        paths.append((source, target, path))

    layer_count = max(layer_of, default=-1) + 1
    layers: list[list[int]] = [[] for _ in range(layer_count)]
    for vertex, layer in enumerate(vlayer):
        layers[layer].append(vertex)
    pos = [0] * len(vlayer)
    _index(layers, pos)

    best = [list(row) for row in layers]
    best_crossings = _crossings(layers, down, pos)
    for _ in range(sweeps):
        for layer in range(1, layer_count):
            _reorder(layers[layer], up, pos)
        for layer in range(layer_count - 2, -1, -1):
            _reorder(layers[layer], down, pos)
        crossings = _crossings(layers, down, pos)
        if crossings < best_crossings:
            best_crossings = crossings
            best = [list(row) for row in layers]
    layers = best
    _index(layers, pos)

    widest = max((len(row) for row in layers), default=0)
    coords: list[Point] = [(0.0, 0.0)] * len(vlayer)
    for layer, row in enumerate(layers):
        offset = (widest - len(row)) / 2
        for order, vertex in enumerate(row):
            coords[vertex] = (
                margin + (offset + order) * node_gap,
                margin + layer * layer_gap,
            )
    nodes = tuple(
        NodePlacement(node, layer_of[node], pos[node], *coords[node])
        for node in range(count)
    )
    edges = tuple(
        EdgePath(source, target, tuple(coords[v] for v in path))
        for source, target, path in paths
    )
    width = 2 * margin + max(widest - 1, 0) * node_gap
    height = 2 * margin + max(layer_count - 1, 0) * layer_gap
    return GraphLayout(nodes, edges, width, height, layer_count, best_crossings)


def _index(layers: list[list[int]], pos: list[int]) -> None:
    for row in layers:
        for order, vertex in enumerate(row):
            pos[vertex] = order


def _reorder(row: list[int], neighbours: list[list[int]], pos: list[int]) -> None:
    # Barycentre of the neighbours in the adjacent layer; vertices without
    # neighbours keep their place. Ties keep the current order.
    def key(vertex: int) -> tuple[float, int]:
        adjacent = neighbours[vertex]
        if not adjacent:
            return float(pos[vertex]), pos[vertex]
        return sum(pos[a] for a in adjacent) / len(adjacent), pos[vertex]

    row.sort(key=key)
    for order, vertex in enumerate(row):
        pos[vertex] = order


def _crossings(layers: list[list[int]], down: list[list[int]], pos: list[int]) -> int:
    total = 0
    for upper, lower in pairwise(layers):
        ends = sorted((pos[u], pos[w]) for u in upper for w in down[u])
        total += _inversions([w for _, w in ends], len(lower))
    return total


def _inversions(values: list[int], size: int) -> int:
    # Pairs i < j with values[i] > values[j], via a Fenwick tree.
    tree = [0] * (size + 1)
    seen = 0
    total = 0
    for value in values:
        index = value + 1
        not_greater = 0
        while index > 0:
            not_greater += tree[index]
            index -= index & -index
        total += seen - not_greater
        index = value + 1
        while index <= size:
            tree[index] += 1
            index += index & -index
        seen += 1
    return total
