from __future__ import annotations

import math
from collections import Counter

from analysis import RegionStatistics, entropy
from solver import (
    ConstraintSystem,
    CountConstrainedEnumerator,
    EnumerationCache,
    RegionDecomposer,
    build_cache_key,
)

from .probability_result import ProbabilityResult


class ProbabilityEngine:
    """Perform exact probability analysis."""

    def __init__(self, cache: EnumerationCache | None = None) -> None:
        """Initialize the engine.

        Args:
            cache: Optional enumeration cache.
        """
        self._cache = cache or EnumerationCache()

    def _validate_probability_pair(
        self, mine_probability: float, safe_probability: float
    ) -> None:
        """Validate probability consistency.

        Args:
            mine_probability: Mine probability.
            safe_probability: Safe probability.

        Raises:
            ValueError: Probability invariants violated.
        """
        if not 0.0 <= mine_probability <= 1.0:
            raise ValueError("Mine probability out of range")

        if not 0.0 <= safe_probability <= 1.0:
            raise ValueError("Safe probability out of range")

        if not math.isclose(
            mine_probability + safe_probability, 1.0, rel_tol=0.0, abs_tol=1e-12
        ):
            raise ValueError("Probability pair does not sum to 1")

    def analyze(
        self, constraints: ConstraintSystem, total_mines: int
    ) -> ProbabilityResult:
        """Compute exact probabilities.

        Args:
            constraints: Constraint system.
            total_mines: Required global mine count.

        Returns:
            Probability analysis result.
        """
        key = build_cache_key(constraints)

        cached_count = self._cache.get(key)

        models = CountConstrainedEnumerator(constraints, total_mines).all_models()

        model_count = len(models)

        if cached_count is None:
            self._cache.store(key, model_count)

        variable_ids = sorted(constraints.variable_ids())

        mine_probabilities: dict[int, float] = {}
        safe_probabilities: dict[int, float] = {}
        entropies: dict[int, float] = {}

        forced_safe: set[int] = set()
        forced_mines: set[int] = set()

        if model_count == 0:
            for variable_id in variable_ids:
                mine_probabilities[variable_id] = 0.0
                safe_probabilities[variable_id] = 0.0
                entropies[variable_id] = 0.0

        else:
            mine_counts: Counter[int] = Counter()

            for model in models:
                for variable_id, value in model.items():
                    if value:
                        mine_counts[variable_id] += 1

            for variable_id in variable_ids:
                mine_probability = mine_counts[variable_id] / model_count

                safe_probability = 1.0 - mine_probability

                self._validate_probability_pair(mine_probability, safe_probability)

                mine_probabilities[variable_id] = mine_probability
                safe_probabilities[variable_id] = safe_probability
                entropies[variable_id] = entropy(mine_probability)

                if mine_probability == 0.0:
                    forced_safe.add(variable_id)

                if mine_probability == 1.0:
                    forced_mines.add(variable_id)

        regions = RegionDecomposer().decompose(constraints)

        stats = RegionStatistics(
            region_count=len(regions),
            frontier_size=len(variable_ids),
            model_count=model_count,
        )

        return ProbabilityResult(
            mine_probabilities=mine_probabilities,
            safe_probabilities=safe_probabilities,
            entropies=entropies,
            forced_safe=frozenset(forced_safe),
            forced_mines=frozenset(forced_mines),
            region_statistics=stats,
            model_count=model_count,
        )
