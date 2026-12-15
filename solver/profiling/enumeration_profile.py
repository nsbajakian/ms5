from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EnumerationProfile:
    """Store enumeration profiling statistics."""

    model_count: int
    branch_count: int
    cache_hits: int
    cache_misses: int
    region_count: int
