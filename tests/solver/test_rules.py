from __future__ import annotations

import itertools

import pytest
from hypothesis import given

from solver import (
    Constraint,
    ContradictionError,
    Rule,
    Source,
    pair_step,
    pair_steps,
    trivial_steps,
)
from tests.strategies import brute_force_models, constraint_systems


def c(cells: set[int], mines: int, source: int = 0) -> Constraint:
    return Constraint(frozenset(cells), mines, Source.clue(source))


def _fixed_cells(constraints: tuple[Constraint, ...]) -> set[int]:
    models = list(brute_force_models(constraints))
    cells = set().union(*(x.cells for x in constraints))
    return {cell for cell in cells if len({m[cell] for m in models}) == 1}


@given(constraint_systems())
def test_rules_are_sound(constraints: tuple[Constraint, ...]) -> None:
    for step in trivial_steps(constraints) + pair_steps(constraints):
        for model in brute_force_models(step.premises):
            assert not any(model[cell] for cell in step.safe)
            assert all(model[cell] for cell in step.mines)


@given(constraint_systems(max_cells=7, max_constraints=4))
def test_t0_t1_complete_for_every_pair(constraints: tuple[Constraint, ...]) -> None:
    for left, right in itertools.combinations(constraints, 2):
        pair = (left, right)
        found = trivial_steps(pair) + pair_steps(pair)
        decided = set().union(*(s.conclusions for s in found))
        assert _fixed_cells(pair) <= decided
    for single in constraints:
        decided = set().union(*(s.conclusions for s in trivial_steps((single,))))
        assert _fixed_cells((single,)) <= decided


def test_trivial_rules() -> None:
    steps = trivial_steps((c({1, 2}, 0), c({3}, 1, 1), c({4, 5}, 1, 2), c(set(), 0, 3)))
    assert [(s.rule, s.safe, s.mines) for s in steps] == [
        (Rule.ZERO, {1, 2}, frozenset()),
        (Rule.FULL, frozenset(), {3}),
    ]


def test_pair_subset_and_overlap() -> None:
    subset = pair_step(c({0, 1}, 1), c({0, 1, 2}, 2, 1))
    assert subset is not None
    assert (subset.rule, subset.mines) == (Rule.SUBSET, {2})
    assert subset.tier == 1
    # Overlap {1,2} holds exactly 1 mine: cell 0 is safe, cells 3-4 are mines.
    overlap = pair_step(c({0, 1, 2}, 1), c({1, 2, 3, 4}, 3, 1))
    assert overlap is not None
    assert (overlap.rule, overlap.safe, overlap.mines) == (Rule.OVERLAP, {0}, {3, 4})


def test_pair_no_deduction_cases() -> None:
    assert pair_step(c({0, 1}, 1), c({0, 1}, 1, 1)) is None
    assert pair_step(c({0, 1}, 1), c({2, 3}, 1, 1)) is None
    assert pair_step(c({0, 1}, 1), c({1, 2}, 1, 1)) is None


def test_pair_contradictions() -> None:
    with pytest.raises(ContradictionError):
        pair_step(c({0, 1}, 1), c({0, 1}, 2, 1))
    with pytest.raises(ContradictionError):
        pair_step(c({0}, 1), c({0, 1}, 0, 1))


def test_pair_steps_visit_each_pair_once() -> None:
    a, b = c({0, 1}, 1), c({0, 1, 2}, 1, 1)
    assert len(pair_steps((a, b))) == 1
    assert pair_steps((a, c({5}, 0, 2))) == []
