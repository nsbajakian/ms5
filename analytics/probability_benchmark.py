from __future__ import annotations

from collections.abc import Callable

from .benchmark_result import BenchmarkResult
from .benchmark_suite import BenchmarkSuite


class ProbabilityBenchmark:
    """Benchmark probability workloads."""

    def __init__(self) -> None:
        """Initialize the benchmark."""
        self._suite = BenchmarkSuite()

    def run(
        self,
        probability: Callable[[], object],
        *,
        model_count: int = 0,
        proof_depth: int = 0,
        frontier_size: int = 0,
    ) -> BenchmarkResult:
        """Execute a probability benchmark.

        Args:
            probability: Probability workload.
            model_count: Associated model count.
            proof_depth: Associated proof depth.
            frontier_size: Associated frontier size.

        Returns:
            Benchmark result.
        """
        return self._suite.measure(
            probability=probability,
            model_count=model_count,
            proof_depth=proof_depth,
            frontier_size=frontier_size,
        )
