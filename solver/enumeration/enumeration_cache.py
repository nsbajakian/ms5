from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass

from solver.models import ConstraintSystem


@dataclass(frozen=True, slots=True)
class EnumerationKey:
    """Cache key for a normalized constraint system."""

    constraints: tuple[tuple[frozenset[int], int], ...]


@dataclass(frozen=True, slots=True)
class CacheStatistics:
    """Expose cache metrics."""

    hits: int
    misses: int
    stores: int
    evictions: int
    size: int


class EnumerationCache:
    """Store enumeration results."""

    def __init__(self, max_entries: int | None = None) -> None:
        """Initialize cache.

        Args:
            max_entries: Optional cache-capacity limit.
        """
        self._cache: OrderedDict[EnumerationKey, int] = OrderedDict()

        self._max_entries = max_entries

        self._hits = 0
        self._misses = 0
        self._stores = 0
        self._evictions = 0

    def get(self, key: EnumerationKey) -> int | None:
        """Retrieve a cached count.

        Args:
            key: Cache key.

        Returns:
            Cached value if present.
        """
        value = self._cache.get(key)

        if value is None:
            self._misses += 1
            return None

        self._hits += 1

        self._cache.move_to_end(key)

        return value

    def store(self, key: EnumerationKey, value: int) -> None:
        """Store an enumeration result.

        Args:
            key: Cache key.
            value: Cached model count.
        """
        self._stores += 1

        self._cache[key] = value

        self._cache.move_to_end(key)

        if self._max_entries is not None and len(self._cache) > self._max_entries:
            self._cache.popitem(last=False)

            self._evictions += 1

    def invalidate(self, key: EnumerationKey) -> None:
        """Remove a cache entry.

        Args:
            key: Cache key.
        """
        self._cache.pop(key, None)

    def clear(self) -> None:
        """Clear all cache contents."""
        self._cache.clear()

    def statistics(self) -> CacheStatistics:
        """Return cache statistics.

        Returns:
            Immutable statistics snapshot.
        """
        return CacheStatistics(
            hits=self._hits,
            misses=self._misses,
            stores=self._stores,
            evictions=self._evictions,
            size=len(self._cache),
        )


def build_cache_key(system: ConstraintSystem) -> EnumerationKey:
    """Create a cache key from a constraint system.

    Args:
        system: Constraint system.

    Returns:
        Normalized cache key.
    """
    canonical = system.canonicalized()

    return EnumerationKey(
        tuple(
            (constraint.variables, constraint.total)
            for constraint in canonical.constraints
        )
    )
