from __future__ import annotations

from collections.abc import Callable

from .benchmark_result import BenchmarkResult
from .benchmark_suite import BenchmarkSuite


class GenerationBenchmark:
    """Benchmark generation and realization workloads."""

    def __init__(self) -> None:
        """Initialize the benchmark."""
        self._suite = BenchmarkSuite()

    def run(
        self,
        *,
        generation: Callable[[], object],
        realization: Callable[[], object] | None = None,
        model_count: int = 0,
        proof_depth: int = 0,
        frontier_size: int = 0,
    ) -> BenchmarkResult:
        """Execute a generation benchmark.

        Args:
            generation: Generation workload.
            realization: Optional realization workload.
            model_count: Associated model count.
            proof_depth: Associated proof depth.
            frontier_size: Associated frontier size.

        Returns:
            Benchmark result.
        """
        return self._suite.measure(
            generation=generation,
            realization=realization,
            model_count=model_count,
            proof_depth=proof_depth,
            frontier_size=frontier_size,
        )
