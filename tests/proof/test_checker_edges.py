"""Checker boundary cases added after mutation testing (docs/mutation.md)."""

from __future__ import annotations

import pytest

from board import Board, Grid, OpeningPolicy
from proof import ProofChecker, ProofError
from solver import Constraint, Proof, ProofStep, Rule, Source
from tests.fixtures import ONE_TWO_ONE


def test_first_click_just_past_the_grid_is_rejected_cleanly() -> None:
    # Cell 9 is one past the last cell of the 3x3 board: a ProofError,
    # not an IndexError from looking up its clue.
    with pytest.raises(ProofError, match="safe cell"):
        ProofChecker().check(ONE_TWO_ONE, Proof(9, ()), OpeningPolicy.SAFE_CELL)


def test_premise_may_cover_every_neighbour_of_its_source() -> None:
    # 2x1 board, mine in cell 1. Clicking cell 0 shows 1, and its only
    # neighbour is cell 1, so the premise names all of its neighbours.
    board = Board(Grid(2, 1), frozenset({1}))
    premise = Constraint(frozenset({1}), 1, Source.clue(0))
    step = ProofStep(Rule.FULL, (premise,), mines=frozenset({1}))
    ProofChecker().check(board, Proof(0, (step,)), OpeningPolicy.SAFE_CELL)
