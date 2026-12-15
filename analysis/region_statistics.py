from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RegionStatistics:
    """Describe frontier-region statistics."""

    region_count: int
    frontier_size: int
    model_count: int
