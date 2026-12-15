from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from generator.proof import Proof

from .proof_graph import ProofEdge, ProofGraph, ProofNode


class ProofGraphBuilder:
    """Build proof dependency graphs."""

    def build(self, proof: Proof) -> ProofGraph:
        """Build a dependency graph.

        Args:
            proof: Proof to convert.

        Returns:
            Generated graph.
        """
        nodes = tuple(
            ProofNode(
                node_id=index,
                proof_step_index=index,
                rule=step.rule,
                inputs=tuple(sorted(step.inputs)),
                outputs=tuple(sorted(step.outputs)),
            )
            for index, step in enumerate(proof.steps)
        )

        edges: list[ProofEdge] = []
        produced_by: dict[int, int] = {}

        for target_index, step in enumerate(proof.steps):
            shared_by_source: dict[int, set[int]] = {}

            for variable in step.inputs:
                source_index = produced_by.get(variable)

                if source_index is None:
                    continue

                shared_by_source.setdefault(source_index, set()).add(variable)

            for source_index, variables in sorted(shared_by_source.items()):
                edges.append(
                    ProofEdge(
                        source_id=source_index,
                        target_id=target_index,
                        shared_variables=tuple(sorted(variables)),
                    )
                )

            for variable in step.outputs:
                produced_by[variable] = target_index

        return ProofGraph(nodes=nodes, edges=tuple(edges))
