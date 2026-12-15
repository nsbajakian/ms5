from __future__ import annotations

from analytics import BenchmarkResult, BenchmarkSuite


def test_measure_runs_only_given_workloads() -> None:
    calls: list[str] = []
    result = BenchmarkSuite().measure(
        generation=lambda: calls.append("g"),
        model_count=3,
        proof_depth=2,
        frontier_size=1,
    )
    assert calls == ["g"]
    assert isinstance(result, BenchmarkResult)
    assert result.generation_time_ms >= 0.0
    assert result.realization_time_ms == 0.0
    assert (result.model_count, result.proof_depth, result.frontier_size) == (3, 2, 1)
