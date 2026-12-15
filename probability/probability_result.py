from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from analysis import RegionStatistics


@dataclass(frozen=True, slots=True)
class ProbabilityResult:
    """Contain exact probability analysis."""

    mine_probabilities: Mapping[int, float]
    safe_probabilities: Mapping[int, float]
    entropies: Mapping[int, float]

    forced_safe: frozenset[int]
    forced_mines: frozenset[int]

    region_statistics: RegionStatistics
    model_count: int
