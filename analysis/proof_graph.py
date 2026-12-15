from __future__ import annotations

import json
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ProofNode:
    """Represent a proof graph node."""

    node_id: int
    proof_step_index: int
    rule: str
    inputs: tuple[int, ...]
    outputs: tuple[int, ...]

    def __post_init__(self) -> None:
        """Validate node invariants.

        Raises:
            ValueError: Node invariants are violated.
        """
        if self.node_id < 0:
            raise ValueError("node_id must be non-negative")

        if self.proof_step_index != self.node_id:
            raise ValueError("proof_step_index must equal node_id")

        if self.inputs != tuple(sorted(self.inputs)):
            raise ValueError("inputs must be stored in ascending order")

        if self.outputs != tuple(sorted(self.outputs)):
            raise ValueError("outputs must be stored in ascending order")


@dataclass(frozen=True, slots=True)
class ProofEdge:
    """Represent a proof dependency edge."""

    source_id: int
    target_id: int
    shared_variables: tuple[int, ...]

    def __post_init__(self) -> None:
        """Validate edge invariants.

        Raises:
            ValueError: Edge invariants are violated.
        """
        if self.source_id >= self.target_id:
            raise ValueError("source_id must be less than target_id")

        if not self.shared_variables:
            raise ValueError("shared_variables must not be empty")

        if self.shared_variables != tuple(sorted(self.shared_variables)):
            raise ValueError("shared_variables must be sorted")


@dataclass(frozen=True, slots=True)
class ProofGraph:
    """Represent a proof dependency graph."""

    nodes: tuple[ProofNode, ...]
    edges: tuple[ProofEdge, ...]

    def __post_init__(self) -> None:
        """Validate graph invariants.

        Raises:
            ValueError: Graph invariants are violated.
        """
        for expected_id, node in enumerate(self.nodes):
            if node.node_id != expected_id:
                raise ValueError("node ids must be contiguous")

        edge_keys: set[tuple[int, int]] = set()

        for edge in self.edges:
            key = (edge.source_id, edge.target_id)

            if key in edge_keys:
                raise ValueError("duplicate edges are not allowed")

            edge_keys.add(key)

    def serialize(self) -> str:
        """Serialize graph deterministically.

        Returns:
            Canonical JSON serialization.
        """
        return json.dumps(
            {
                "nodes": [
                    {
                        "id": node.node_id,
                        "rule": node.rule,
                        "inputs": list(node.inputs),
                        "outputs": list(node.outputs),
                    }
                    for node in sorted(self.nodes, key=lambda n: n.node_id)
                ],
                "edges": [
                    {
                        "source": edge.source_id,
                        "target": edge.target_id,
                        "shared_variables": list(edge.shared_variables),
                    }
                    for edge in sorted(
                        self.edges, key=lambda e: (e.source_id, e.target_id)
                    )
                ],
            },
            separators=(",", ":"),
        )
