"""Exact mine probabilities for every unknown cell. Read-only."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from fractions import Fraction
from types import MappingProxyType

from .enumeration import RegionCache, combine, region_cells, split_regions
from .knowledge import KnowledgeState


def entropy(probability: float) -> float:
    """Compute Shannon entropy for a Bernoulli variable.

    Args:
        probability: Event probability.

    Returns:
        Shannon entropy in bits.

    Raises:
        ValueError: Probability is outside [0.0, 1.0].
    """
    if not 0.0 <= probability <= 1.0:
        raise ValueError("Probability must be within [0.0, 1.0]")
    if probability in (0.0, 1.0):
        return 0.0
    return -(
        probability * math.log2(probability)
        + (1.0 - probability) * math.log2(1.0 - probability)
    )


class ProbabilityStatus(StrEnum):
    """Whether exact probabilities could be computed."""

    EXACT = "exact"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class ProbabilityResult:
    """Mine probabilities for the unknown cells of one state.

    ``model_count`` is the number of full mine layouts consistent with
    everything known, including the global mine count. When ``status``
    is ``UNAVAILABLE`` (a region exceeded the cap), the mappings are
    empty and ``model_count`` is zero.
    """

    status: ProbabilityStatus
    mine_probability: Mapping[int, Fraction] = field(
        default_factory=lambda: MappingProxyType({})
    )
    model_count: int = 0
    region_count: int = 0
    largest_region: int = 0

    @property
    def forced_safe(self) -> frozenset[int]:
        """Return cells that are safe in every layout.

        Returns:
            Cells with probability 0.
        """
        return frozenset(c for c, p in self.mine_probability.items() if p == 0)

    @property
    def forced_mines(self) -> frozenset[int]:
        """Return cells that are mines in every layout.

        Returns:
            Cells with probability 1.
        """
        return frozenset(c for c, p in self.mine_probability.items() if p == 1)

    def probability(self, cell: int) -> float:
        """Return a cell's mine probability.

        Args:
            cell: Unknown cell.

        Returns:
            Probability as a float.
        """
        return float(self.mine_probability[cell])

    def entropy(self, cell: int) -> float:
        """Return a cell's Shannon entropy in bits.

        Args:
            cell: Unknown cell.

        Returns:
            Entropy; 0 for decided cells, 1 for a coin flip.
        """
        return entropy(self.probability(cell))


class ProbabilityEngine:
    """Compute exact probabilities from region count tables."""

    def __init__(self, region_cap: int = 40, cache: RegionCache | None = None) -> None:
        """Initialize the engine.

        Args:
            region_cap: Largest region (in cells) to enumerate.
            cache: Region-table cache; a private one is made if omitted.
        """
        self._region_cap = region_cap
        self._cache = cache if cache is not None else RegionCache()

    def analyze(self, state: KnowledgeState) -> ProbabilityResult:
        """Analyze a state.

        Args:
            state: Current knowledge.

        Returns:
            Probability result.

        Raises:
            ContradictionError: No layout is consistent with the state.
        """
        regions = split_regions(state.clue_constraints())
        sizes = [len(region_cells(r)) for r in regions]
        largest = max(sizes, default=0)
        if largest > self._region_cap:
            return ProbabilityResult(
                ProbabilityStatus.UNAVAILABLE,
                region_count=len(regions),
                largest_region=largest,
            )
        tables = [self._cache.table(r) for r in regions]
        frontier = frozenset().union(*(region_cells(r) for r in regions))
        dist = combine(tables, state.unknown - frontier, state.remaining_mines)
        probabilities = {
            cell: Fraction(weight, dist.total)
            for cell, weight in dist.mine_weight.items()
        }
        off = Fraction(dist.off_weight, dist.total)
        probabilities.update(dict.fromkeys(dist.off_cells, off))
        return ProbabilityResult(
            ProbabilityStatus.EXACT,
            MappingProxyType(probabilities),
            dist.total,
            len(regions),
            largest,
        )
