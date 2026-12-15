from __future__ import annotations

from fractions import Fraction
from itertools import combinations

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from board import Board, Grid
from proof import check_implication
from solver import Constraint, ContradictionError, KnowledgeState, Oracle, Source
from solver.enumeration import (
    RegionCache,
    combine,
    enumerate_region,
    region_cells,
    split_regions,
)
from solver.rules import global_steps, region_steps
from tests.strategies import boards, brute_force_models, constraint_systems


def c(cells: set[int], mines: int, source: int = 0) -> Constraint:
    return Constraint(frozenset(cells), mines, Source.clue(source))


@given(constraint_systems(max_cells=9, max_constraints=6))
def test_region_tables_match_brute_force(constraints: tuple[Constraint, ...]) -> None:
    for region in split_regions(constraints):
        table = enumerate_region(region)
        models = list(brute_force_models(region))
        assert table.model_count == len(models)
        for k, count in table.counts.items():
            with_k = [m for m in models if sum(m.values()) == k]
            assert count == len(with_k)
            for cell in table.cells:
                assert table.cell_counts[k].get(cell, 0) == sum(m[cell] for m in with_k)
        assert set(table.cells) == region_cells(region)


@given(constraint_systems(max_cells=9, max_constraints=6))
def test_regions_partition_constraints(constraints: tuple[Constraint, ...]) -> None:
    regions = split_regions(constraints)
    assert sorted(map(id, (x for r in regions for x in r))) == sorted(
        map(id, constraints)
    )
    for left, right in combinations(regions, 2):
        assert not region_cells(left) & region_cells(right)


def test_split_skips_empty_constraints_and_orders_regions() -> None:
    regions = split_regions((c({5, 6}, 1), c(set(), 0), c({1, 2}, 1), c({2, 3}, 1)))
    assert [region_cells(r) for r in regions] == [{1, 2, 3}, {5, 6}]


def test_unsatisfiable_region() -> None:
    with pytest.raises(ContradictionError):
        enumerate_region((c({1, 2}, 2), c({2, 3}, 0)))


def test_cache_hits_and_eviction() -> None:
    cache = RegionCache(max_entries=1)
    a, b = (c({1, 2}, 1),), (c({3, 4}, 1),)
    assert cache.table(a) is cache.table((c({1, 2}, 1, source=9),))
    assert (cache.hits, cache.misses, len(cache)) == (1, 1, 1)
    cache.table(b)
    assert len(cache) == 1
    cache.table(a)
    assert cache.misses == 3


def _view(board: Board) -> KnowledgeState | None:
    safe = [x for x in board.grid.cells() if not board.is_mine(x)]
    if not safe:
        return None
    return Oracle(board).start(safe[0])


def _global_brute_force(state: KnowledgeState) -> tuple[int, dict[int, int]]:
    unknown = sorted(state.unknown)
    constraints = state.clue_constraints()
    total = 0
    mine_count = dict.fromkeys(unknown, 0)
    for mines in combinations(unknown, state.remaining_mines):
        chosen = set(mines)
        assignment = {cell: cell in chosen for cell in unknown}
        if all(x.is_satisfied(assignment) for x in constraints):
            total += 1
            for cell in chosen:
                mine_count[cell] += 1
    return total, mine_count


@given(boards(max_width=5, max_height=4, max_density=0.35))
def test_combined_distribution_matches_brute_force(board: Board) -> None:
    state = _view(board)
    assume(state is not None and len(state.unknown) <= 16)
    assert state is not None
    regions = split_regions(state.clue_constraints())
    tables = [enumerate_region(r) for r in regions]
    frontier = frozenset().union(*(region_cells(r) for r in regions))
    dist = combine(tables, state.unknown - frontier, state.remaining_mines)
    total, mine_count = _global_brute_force(state)
    for cell in frontier:
        assert Fraction(dist.mine_weight[cell], dist.total) == Fraction(
            mine_count[cell], total
        )
    for cell in dist.off_cells:
        assert Fraction(dist.off_weight, dist.total) == Fraction(
            mine_count[cell], total
        )


def test_combine_detects_impossible_counts() -> None:
    table = enumerate_region((c({1, 2}, 1),))
    with pytest.raises(ContradictionError):
        combine([table], frozenset({3}), 5)


@given(boards(max_width=5, max_height=4, max_density=0.35), st.integers(1, 40))
def test_t2_t3_sound_and_complete(board: Board, cap: int) -> None:
    state = _view(board)
    assume(state is not None and len(state.unknown) <= 16)
    assert state is not None
    constraints = state.clue_constraints()

    for step in region_steps(constraints, RegionCache(), cap):
        check_implication(step.premises, step.safe, step.mines)
    for region in split_regions(constraints):
        if len(region_cells(region)) <= cap:
            models = list(brute_force_models(region))
            fixed = {
                x for x in region_cells(region) if len({m[x] for m in models}) == 1
            }
            decided = set().union(
                *(s.conclusions for s in region_steps(region, RegionCache(), cap))
            )
            assert fixed <= decided

    steps = global_steps(state, constraints, RegionCache(), cap)
    for step in steps:
        check_implication(step.premises, step.safe, step.mines)
    if all(len(region_cells(r)) <= cap for r in split_regions(constraints)):
        total, mine_count = _global_brute_force(state)
        fixed = {x for x, n in mine_count.items() if n in (0, total)}
        assert fixed == set().union(*(s.conclusions for s in steps))
    else:
        assert steps == []


def test_global_rule_decides_off_frontier_cells() -> None:
    # 1x5: cell 0 opened showing 1, one mine in total. Cell 1 must be the
    # mine, so the off-frontier cells 2-4 are safe.
    state = KnowledgeState(Grid(5, 1), 1, {0: 1})
    (step,) = global_steps(state, state.clue_constraints(), RegionCache(), 10)
    assert step.safe == {2, 3, 4}
    assert step.mines == {1}
    # Four mines in four unknown cells: everything is a mine.
    state = KnowledgeState(Grid(5, 1), 4, {0: 1})
    (step,) = global_steps(state, state.clue_constraints(), RegionCache(), 10)
    assert step.mines == {1, 2, 3, 4}
