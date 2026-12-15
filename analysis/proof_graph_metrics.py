from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from .proof_graph import ProofGraph


@dataclass(frozen=True, slots=True)
class ProofGraphMetrics:
    """Store graph-complexity metrics."""

    proof_depth: int
    longest_path: int
    root_count: int
    leaf_count: int
    maximum_fan_in: int
    maximum_fan_out: int


class ProofGraphAnalyzer:
    """Analyze proof dependency graphs."""

    def analyze(self, graph: ProofGraph) -> ProofGraphMetrics:
        """Analyze a graph.

        Args:
            graph: Graph to analyze.

        Returns:
            Computed metrics.
        """
        if not graph.nodes:
            return ProofGraphMetrics(
                proof_depth=0,
                longest_path=0,
                root_count=0,
                leaf_count=0,
                maximum_fan_in=0,
                maximum_fan_out=0,
            )

        incoming: dict[int, set[int]] = defaultdict(set)
        outgoing: dict[int, set[int]] = defaultdict(set)

        for edge in graph.edges:
            outgoing[edge.source_id].add(edge.target_id)
            incoming[edge.target_id].add(edge.source_id)

        roots = [node.node_id for node in graph.nodes if not incoming[node.node_id]]

        leaves = [node.node_id for node in graph.nodes if not outgoing[node.node_id]]

        depths: dict[int, int] = {}

        def depth(node_id: int) -> int:
            """Compute node depth.

            Args:
                node_id: Node identifier.

            Returns:
                Maximum root-to-node depth for the node.
            """
            if node_id in depths:
                return depths[node_id]

            parents = incoming[node_id]

            if not parents:
                depths[node_id] = 1
            else:
                depths[node_id] = max(depth(parent) for parent in parents) + 1

            return depths[node_id]

        for node in graph.nodes:
            depth(node.node_id)

        longest_path = max(depths.values())

        return ProofGraphMetrics(
            proof_depth=longest_path,
            longest_path=longest_path,
            root_count=len(roots),
            leaf_count=len(leaves),
            maximum_fan_in=max(
                (len(incoming[node.node_id]) for node in graph.nodes), default=0
            ),
            maximum_fan_out=max(
                (len(outgoing[node.node_id]) for node in graph.nodes), default=0
            ),
        )
