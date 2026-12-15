from __future__ import annotations

from dataclasses import dataclass

from analysis import ProofMetrics


@dataclass(frozen=True, slots=True)
class ProofObjectives:
    """Define active proof-growth objectives."""

    min_depth: int = 0
    min_deductions: int = 0
    min_frontier: int = 0
    min_overlap_steps: int = 0
    min_branching_factor: int = 0

    def satisfied_by(self, metrics: ProofMetrics) -> bool:
        """Determine whether metrics satisfy objectives.

        Args:
            metrics: Metrics to evaluate.

        Returns:
            True when all objectives are satisfied.
        """
        return (
            metrics.proof_depth >= self.min_depth
            and metrics.deduction_count >= self.min_deductions
            and metrics.frontier_size >= self.min_frontier
            and metrics.overlap_steps >= self.min_overlap_steps
            and metrics.branching_factor >= self.min_branching_factor
        )
