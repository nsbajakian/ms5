# analysis/proof_metrics.py

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from generator.proof import Proof
    from generator.proof_state import ProofState


@dataclass(frozen=True, slots=True)
class ProofMetrics:
    """Store metrics describing proof complexity."""

    proof_depth: int
    deduction_count: int
    frontier_size: int
    overlap_steps: int
    branching_factor: float

    def satisfies(
        self,
        *,
        min_depth: int,
        min_deductions: int,
        min_frontier: int,
        min_overlap_steps: int,
        min_branching_factor: int = 0,
    ) -> bool:
        """Determine whether metrics satisfy minimum requirements.

        Args:
            min_depth: Minimum proof depth.
            min_deductions: Minimum deduction count.
            min_frontier: Minimum frontier size.
            min_overlap_steps: Minimum overlap-step count.
            min_branching_factor: Minimum branching factor.

        Returns:
            True if all minimum requirements are satisfied;
            otherwise False.
        """
        return (
            self.proof_depth >= min_depth
            and self.deduction_count >= min_deductions
            and self.frontier_size >= min_frontier
            and self.overlap_steps >= min_overlap_steps
            and self.branching_factor >= min_branching_factor
        )


def analyze_proof(proof: Proof, state: ProofState) -> ProofMetrics:
    """Compute metrics for a proof.

    Args:
        proof: Proof to analyze.
        state: Resulting proof state.

    Returns:
        Calculated proof metrics.
    """
    overlap_steps = sum(1 for step in proof.steps if step.rule.startswith("Overlap"))

    return ProofMetrics(
        proof_depth=len(proof.steps),
        deduction_count=sum(len(step.outputs) for step in proof.steps),
        frontier_size=len(state.frontier),
        overlap_steps=overlap_steps,
        branching_factor=1.0,
    )
