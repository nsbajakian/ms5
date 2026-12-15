from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class BenchmarkResult:
    """Store immutable benchmark measurements."""

    generation_time_ms: float
    realization_time_ms: float
    enumeration_time_ms: float
    probability_time_ms: float
    model_count: int
    proof_depth: int
    frontier_size: int
