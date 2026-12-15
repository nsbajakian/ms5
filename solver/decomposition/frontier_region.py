from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FrontierRegion:
    """Represent an independent frontier region."""

    variables: frozenset[int]
    constraint_indexes: frozenset[int]
