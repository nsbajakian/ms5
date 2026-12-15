from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from analysis.proof_graph import ProofGraph

if TYPE_CHECKING:
    from generator.explanation import ProofExplanation


@dataclass(frozen=True, slots=True)
class ExplanationGraphNode:
    """Connect a graph node to its explanation."""

    node_id: int
    explanation_index: int
    rule: str
    outputs: tuple[int, ...]


class ExplanationGraphMapper:
    """Map proof-graph nodes to explanation nodes."""

    def build(
        self, graph: ProofGraph, explanation: ProofExplanation
    ) -> tuple[ExplanationGraphNode, ...]:
        """Build explanation mappings.

        Args:
            graph: Proof graph.
            explanation: Explanation sequence.

        Returns:
            Immutable explanation mappings.

        Raises:
            ValueError: Graph/explanation mismatch.
        """
        if len(graph.nodes) != explanation.step_count:
            raise ValueError("graph and explanation lengths differ")

        mappings: list[ExplanationGraphNode] = []

        for node, step in zip(graph.nodes, explanation.steps, strict=True):
            if node.rule != step.rule:
                raise ValueError("rule mismatch")

            if node.outputs != tuple(sorted(step.derived_outputs)):
                raise ValueError("output mismatch")

            mappings.append(
                ExplanationGraphNode(
                    node_id=node.node_id,
                    explanation_index=node.node_id,
                    rule=node.rule,
                    outputs=node.outputs,
                )
            )

        return tuple(mappings)
