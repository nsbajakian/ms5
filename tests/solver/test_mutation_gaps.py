"""Tests added after mutation testing (see docs/mutation.md).

Each test pins behaviour that a surviving mutant changed without any
existing test noticing.
"""

from __future__ import annotations

import math
from fractions import Fraction
from itertools import product

import pytest

from board import Grid
from solver import (
    Constraint,
    KnowledgeState,
    ProbabilityEngine,
    ProbabilityStatus,
    Source,
    entropy,
)
from solver.enumeration import (
    _convolve,
    combine,
    enumerate_region,
    region_cells,
    split_regions,
)


def c(cells: set[int], mines: int, source: int = 0) -> Constraint:
    return Constraint(frozenset(cells), mines, Source.clue(source))


def test_regions_are_ordered_by_their_smallest_cell() -> None:
    # Region A = {1, 8, 9} (via two constraints), region B = {2, 3}.
    # Ordering by any other key (largest cell, or the largest of the
    # constraints' smallest cells) puts B first.
    regions = split_regions((c({1, 8}, 1), c({8, 9}, 1, 1), c({2, 3}, 1, 2)))
    assert [region_cells(r) for r in regions] == [{1, 8, 9}, {2, 3}]


def test_enumeration_counts_search_nodes() -> None:
    # {1} = 1: root, then only "mine" survives pruning -> 2 nodes.
    assert enumerate_region((c({1}, 1),)).nodes == 2
    # {1, 2} = 1: root, 1 safe -> (2 safe pruned, 2 mine leaf),
    # 1 mine -> (2 safe leaf, 2 mine pruned) -> 5 nodes.
    assert enumerate_region((c({1, 2}, 1),)).nodes == 5


def test_convolution_accumulates_colliding_totals() -> None:
    assert _convolve({0: 1, 1: 2}, {0: 3, 1: 4}) == {0: 3, 1: 10, 2: 8}


def test_combine_with_colliding_region_totals_matches_brute_force() -> None:
    # Each region holds 1 or 2 mines, so frontier totals collide
    # (1 + 2 == 2 + 1). Two off-frontier cells take the rest.
    left = (c({1, 2}, 1), c({2, 3}, 1, 1))
    right = (c({4, 5}, 1, 2), c({5, 6}, 1, 3))
    off = frozenset({10, 11})
    remaining = 3
    dist = combine([enumerate_region(left), enumerate_region(right)], off, remaining)

    constraints = left + right
    cells = [1, 2, 3, 4, 5, 6, 10, 11]
    total = 0
    mine_count = dict.fromkeys(cells, 0)
    for values in product((False, True), repeat=len(cells)):
        assignment = dict(zip(cells, values, strict=True))
        if sum(values) != remaining:
            continue
        if all(x.is_satisfied(assignment) for x in constraints):
            total += 1
            for cell, value in assignment.items():
                mine_count[cell] += value
    assert total > 0
    for cell in (1, 2, 3, 4, 5, 6):
        assert Fraction(dist.mine_weight[cell], dist.total) == Fraction(
            mine_count[cell], total
        )
    assert Fraction(dist.off_weight, dist.total) == Fraction(mine_count[10], total)


def test_entropy_rejects_nan() -> None:
    with pytest.raises(ValueError, match="within"):
        entropy(math.nan)
    with pytest.raises(ValueError, match="within"):
        entropy(-0.25)


def _two_regions() -> KnowledgeState:
    # 5x3 grid. Opening (0, 1) exposes a 5-cell region; opening the
    # corner (4, 0) exposes a separate 3-cell region.
    grid = Grid(5, 3)
    return KnowledgeState(grid, 2, {grid.cell(0, 1): 1, grid.cell(4, 0): 1})


def test_cap_applies_to_the_largest_of_several_regions() -> None:
    state = _two_regions()
    over = ProbabilityEngine(region_cap=4).analyze(state)
    assert over.status is ProbabilityStatus.UNAVAILABLE
    assert (over.region_count, over.largest_region) == (2, 5)
    assert over.model_count == 0
    assert over.mine_probability == {}


def test_a_region_exactly_at_the_cap_is_enumerated() -> None:
    result = ProbabilityEngine(region_cap=5).analyze(_two_regions())
    assert result.status is ProbabilityStatus.EXACT
    assert result.largest_region == 5
    assert result.model_count > 0


def test_no_regions_reports_size_zero() -> None:
    result = ProbabilityEngine().analyze(KnowledgeState(Grid(2, 1), 1))
    assert result.status is ProbabilityStatus.EXACT
    assert (result.region_count, result.largest_region) == (0, 0)
    assert result.mine_probability == {0: Fraction(1, 2), 1: Fraction(1, 2)}
