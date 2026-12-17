"""Why not? Answers for open, decided, undecided and unsearched cells."""

from __future__ import annotations

import pytest

from board import Grid
from game import whynot as whynot_module
from game.whynot import Verdict, WhyNot, why_not
from solver import KnowledgeState, Oracle, Solver, Tier
from solver.witness import Witness, WitnessStatus, consistent
from tests.fixtures import COIN, COIN_CLICK, ONE_TWO_ONE, ONE_TWO_ONE_CLICK


def test_an_open_cell() -> None:
    state = Oracle(COIN).start(COIN_CLICK)
    answer = why_not(state, COIN_CLICK)
    assert answer == WhyNot(COIN_CLICK, Verdict.OPEN)
    assert answer.text(state) == "(2, 2) is already open."


def test_a_cell_the_solver_decides() -> None:
    state = Oracle(ONE_TWO_ONE).start(ONE_TWO_ONE_CLICK)
    safe = why_not(state, 1)
    assert safe.verdict is Verdict.SAFE
    assert safe.explanation is not None
    assert safe.text(state).startswith("(2, 1) can be decided: it is safe. ")
    mine = why_not(state, 0)
    assert mine.verdict is Verdict.MINE
    assert "it is a mine" in mine.text(state)


def test_a_real_guess_has_two_layouts() -> None:
    state = Oracle(COIN).start(COIN_CLICK)
    answer = why_not(state, 0)
    assert answer.verdict is Verdict.UNDECIDED
    assert answer.with_mine is not None and 0 in answer.with_mine
    assert answer.without_mine is not None and 0 not in answer.without_mine
    assert consistent(state, answer.with_mine)
    assert consistent(state, answer.without_mine)
    assert answer.text(state).startswith("Nothing you can see decides (1, 1)")


def test_a_cell_decided_beyond_the_solver_s_rules() -> None:
    state = Oracle(ONE_TWO_ONE).start(ONE_TWO_ONE_CLICK)
    answer = why_not(state, 1, Solver(max_tier=Tier.T0))
    assert answer.verdict is Verdict.SAFE
    assert answer.explanation is None
    assert answer.with_mine is None and answer.without_mine == {0, 2}
    assert "the solver's rules do not reach it" in answer.text(state)
    mine = why_not(state, 0, Solver(max_tier=Tier.T0))
    assert mine.verdict is Verdict.MINE


def test_a_search_that_runs_out(monkeypatch: pytest.MonkeyPatch) -> None:
    state = KnowledgeState(Grid(3, 1), 1)

    def gave_up(*_args: object) -> Witness:
        return Witness(WitnessStatus.GAVE_UP)

    monkeypatch.setattr(whynot_module, "find_layout", gave_up)
    answer = why_not(state, 0)
    assert answer.verdict is Verdict.UNKNOWN
    assert answer.text(state) == (
        "The search for layouts around (1, 1) took too long to finish."
    )


def test_one_side_found_and_the_other_out_of_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = KnowledgeState(Grid(3, 1), 1)

    def half(_state: object, cell: int, mine: bool) -> Witness:
        if mine:
            return Witness(WitnessStatus.FOUND, frozenset({cell}))
        return Witness(WitnessStatus.GAVE_UP)

    monkeypatch.setattr(whynot_module, "find_layout", half)
    assert why_not(state, 0).verdict is Verdict.UNKNOWN
