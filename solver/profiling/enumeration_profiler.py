from __future__ import annotations

from dataclasses import dataclass

from solver.decomposition import RegionDecomposer
from solver.enumeration import EnumerationCache, ModelEnumerator, build_cache_key
from solver.models import ConstraintSystem

from .enumeration_profile import EnumerationProfile


@dataclass(slots=True)
class EnumerationProfiler:
    """Collect read-only enumeration statistics."""

    cache: EnumerationCache | None = None

    def profile(self, constraints: ConstraintSystem) -> EnumerationProfile:
        """Profile enumeration behavior.

        Args:
            constraints: Constraint system to analyze.

        Returns:
            Enumeration statistics.
        """
        cache = self.cache or EnumerationCache()

        key = build_cache_key(constraints)

        cached = cache.get(key)

        if cached is None:
            model_count = ModelEnumerator(constraints).model_count()
            cache.store(key, model_count)

            cache_hits = 0
            cache_misses = 1
        else:
            model_count = cached

            cache_hits = 1
            cache_misses = 0

        variable_count = len(constraints.variable_ids())

        branch_count = 0 if variable_count == 0 else 2**variable_count

        region_count = len(RegionDecomposer().decompose(constraints))

        return EnumerationProfile(
            model_count=model_count,
            branch_count=branch_count,
            cache_hits=cache_hits,
            cache_misses=cache_misses,
            region_count=region_count,
        )
