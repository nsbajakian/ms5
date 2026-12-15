from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from .benchmark_result import BenchmarkResult


@dataclass(frozen=True, slots=True)
class BenchmarkSuite:
    """Execute deterministic benchmark measurements."""

    def measure(
        self,
        *,
        generation: Callable[[], object] | None = None,
        realization: Callable[[], object] | None = None,
        enumeration: Callable[[], object] | None = None,
        probability: Callable[[], object] | None = None,
        model_count: int = 0,
        proof_depth: int = 0,
        frontier_size: int = 0,
    ) -> BenchmarkResult:
        """Execute benchmark measurements.

        Args:
            generation: Optional generation workload.
            realization: Optional realization workload.
            enumeration: Optional enumeration workload.
            probability: Optional probability workload.
            model_count: Model count metadata.
            proof_depth: Proof depth metadata.
            frontier_size: Frontier size metadata.

        Returns:
            Immutable benchmark result.
        """
        return BenchmarkResult(
            generation_time_ms=self._measure_callable(generation),
            realization_time_ms=self._measure_callable(realization),
            enumeration_time_ms=self._measure_callable(enumeration),
            probability_time_ms=self._measure_callable(probability),
            model_count=model_count,
            proof_depth=proof_depth,
            frontier_size=frontier_size,
        )

    def _measure_callable(self, workload: Callable[[], object] | None) -> float:
        """Measure a workload.

        Args:
            workload: Workload to execute.

        Returns:
            Elapsed milliseconds.
        """
        if workload is None:
            return 0.0

        start = time.perf_counter()
        workload()
        end = time.perf_counter()

        return (end - start) * 1000.0
