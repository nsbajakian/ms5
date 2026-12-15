from __future__ import annotations

from analysis import cell_name, explain
from board import Grid
from solver import Constraint, KnowledgeState, ProofStep, Rule, Source, Tier
from solver.enumeration import RegionCache
from solver.rules import global_steps, region_steps

GRID = Grid(5, 5)


def clue(cells: set[int], mines: int, source: int) -> Constraint:
    return Constraint(frozenset(cells), mines, Source.clue(source))


def test_cell_names_are_one_based() -> None:
    assert cell_name(GRID, 0) == "(1, 1)"
    assert cell_name(GRID, 7) == "(3, 2)"


def test_zero_and_full() -> None:
    zero = explain(
        ProofStep(Rule.ZERO, (clue({1, 2}, 0, 6),), safe=frozenset({1, 2})), GRID
    )
    assert zero.text == (
        "(2, 2) needs 0 more mines among (2, 1), (3, 1), so it has no mines left to "
        "place: (2, 1), (3, 1) are safe."
    )
    assert zero.sources == {6}
    full = explain(ProofStep(Rule.FULL, (clue({1}, 1, 6),), mines=frozenset({1})), GRID)
    assert "needs 1 more mine among (2, 1)" in full.text
    assert full.text.endswith("(2, 1) is a mine.")


def test_subset_and_overlap() -> None:
    small, large = clue({0, 1}, 1, 5), clue({0, 1, 2}, 2, 6)
    step = ProofStep(Rule.SUBSET, (large, small), mines=frozenset({2}))
    text = explain(step, GRID).text
    assert text.startswith("(1, 2) needs 1 more mine among (1, 1), (2, 1).")
    assert "hold exactly 1: (3, 1) is a mine." in text
    overlap = ProofStep(
        Rule.OVERLAP,
        (clue({0, 1, 2}, 1, 5), clue({1, 2, 3, 4}, 3, 7)),
        safe=frozenset({0}),
        mines=frozenset({3, 4}),
    )
    text = explain(overlap, GRID).text
    assert "They share (2, 1), (3, 1)" in text
    assert text.endswith("(1, 1) is safe and (4, 1), (5, 1) are mines.")


def test_region_and_global() -> None:
    # Row 1 hidden; row 2 opened as 1 2 2 1 ... built so T2 is needed.
    state = KnowledgeState(Grid(4, 2), 2, {4: 1, 5: 2, 6: 2, 7: 1})
    (step,) = region_steps(state.clue_constraints(), RegionCache(), 10)
    assert step.tier is Tier.T2
    text = explain(step, state.grid).text
    assert text.startswith("Consider the 4 clues around the 4 hidden cells")
    one = KnowledgeState(Grid(5, 1), 1, {0: 1})
    (glob,) = global_steps(one, one.clue_constraints(), RegionCache(), 10)
    text = explain(glob, one.grid).text
    assert text.startswith("1 mine remain among the 4 hidden cells.")
    assert text.endswith("(3, 1), (4, 1), (5, 1) are safe and (2, 1) is a mine.")
