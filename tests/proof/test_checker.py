from __future__ import annotations

import dataclasses

import pytest
from hypothesis import assume, given

from board import Board, OpeningPolicy
from proof import ProofChecker, ProofError, check_implication
from solver import Constraint, Oracle, Proof, ProofStep, Rule, Solver, Source
from tests.fixtures import LINE, LINE_CLICK, ONE_TWO_ONE, ONE_TWO_ONE_CLICK
from tests.strategies import boards

CHECK = ProofChecker().check
SAFE = OpeningPolicy.SAFE_CELL
OPENING = OpeningPolicy.OPENING


def _solve(board: Board, click: int) -> Proof:
    oracle = Oracle(board)
    return Proof(click, Solver().solve(oracle.start(click), oracle).steps)


def _replace_step(proof: Proof, index: int, **changes: object) -> Proof:
    steps = list(proof.steps)
    steps[index] = dataclasses.replace(steps[index], **changes)  # type: ignore[arg-type]
    return Proof(proof.first_click, tuple(steps))


def clue(cells: set[int], mines: int, source: int) -> Constraint:
    return Constraint(frozenset(cells), mines, Source.clue(source))


def total(cells: set[int], mines: int) -> Constraint:
    return Constraint(frozenset(cells), mines, Source.global_count())


GOOD = _solve(ONE_TWO_ONE, ONE_TWO_ONE_CLICK)


def test_valid_proof_passes() -> None:
    CHECK(ONE_TWO_ONE, GOOD, OPENING)
    CHECK(LINE, _solve(LINE, LINE_CLICK), OPENING)


@given(boards(max_width=7, max_height=7, max_density=0.25))
def test_solver_proofs_verify_or_are_incomplete(board: Board) -> None:
    zeros = [
        c for c in board.grid.cells() if not board.is_mine(c) and board.clue(c) == 0
    ]
    assume(zeros)
    oracle = Oracle(board)
    result = Solver().solve(oracle.start(zeros[0]), oracle)
    proof = Proof(zeros[0], result.steps)
    if result.solved:
        CHECK(board, proof, OPENING)
    else:
        with pytest.raises(ProofError, match="every cell"):
            CHECK(board, proof, OPENING)


@given(boards(max_width=7, max_height=7, max_density=0.25))
def test_flipped_conclusions_are_rejected(board: Board) -> None:
    zeros = [
        c for c in board.grid.cells() if not board.is_mine(c) and board.clue(c) == 0
    ]
    assume(zeros)
    oracle = Oracle(board)
    steps = Solver().solve(oracle.start(zeros[0]), oracle).steps
    assume(steps)
    step = steps[0]
    flipped = Proof(
        zeros[0],
        (ProofStep(step.rule, step.premises, safe=step.mines, mines=step.safe),),
    )
    with pytest.raises(ProofError, match=r"does not follow|inconsistent"):
        CHECK(board, flipped, OPENING)


def test_first_click_checks() -> None:
    with pytest.raises(ProofError, match="safe cell"):
        CHECK(ONE_TWO_ONE, Proof(0, ()), SAFE)
    with pytest.raises(ProofError, match="safe cell"):
        CHECK(ONE_TWO_ONE, Proof(99, ()), SAFE)
    with pytest.raises(ProofError, match="opening"):
        CHECK(ONE_TWO_ONE, Proof(4, ()), OPENING)


def test_incomplete_and_out_of_order_proofs() -> None:
    with pytest.raises(ProofError, match="every cell"):
        CHECK(ONE_TWO_ONE, Proof(7, GOOD.steps[:2]), OPENING)
    reordered = Proof(7, (GOOD.steps[2], GOOD.steps[0], GOOD.steps[1]))
    with pytest.raises(ProofError, match="Step 0"):
        CHECK(ONE_TWO_ONE, reordered, OPENING)
    repeated = Proof(7, (GOOD.steps[0], GOOD.steps[0]))
    with pytest.raises(ProofError, match="already-known"):
        CHECK(ONE_TWO_ONE, repeated, OPENING)


def test_bad_premises() -> None:
    # Wrong total.
    bad = _replace_step(GOOD, 0, premises=(clue({0, 1}, 0, 3), clue({0, 1, 2}, 2, 4)))
    with pytest.raises(ProofError, match="total"):
        CHECK(ONE_TWO_ONE, bad, OPENING)
    # Source not open.
    bad = _replace_step(GOOD, 0, premises=(clue({0, 1}, 1, 1), clue({0, 1, 2}, 2, 4)))
    with pytest.raises(ProofError, match="not open"):
        CHECK(ONE_TWO_ONE, bad, OPENING)
    # Cells not neighbours of the source.
    bad = _replace_step(GOOD, 0, premises=(clue({0, 1, 2}, 2, 3),))
    with pytest.raises(ProofError, match="neighbours"):
        CHECK(ONE_TWO_ONE, bad, OPENING)
    # Omits an unknown neighbour.
    bad = _replace_step(GOOD, 0, premises=(clue({0, 1}, 1, 4),))
    with pytest.raises(ProofError, match="not yet known"):
        CHECK(ONE_TWO_ONE, bad, OPENING)
    # Missing premise: the subset step needs both constraints.
    bad = _replace_step(GOOD, 0, premises=(GOOD.steps[0].premises[1],))
    with pytest.raises(ProofError, match="does not follow"):
        CHECK(ONE_TWO_ONE, bad, OPENING)


def test_recorded_reveals_must_match() -> None:
    bad = _replace_step(GOOD, 2, revealed=frozenset({1, 5}))
    with pytest.raises(ProofError, match="reveals"):
        CHECK(ONE_TWO_ONE, bad, OPENING)


def test_global_premise_is_checked() -> None:
    # After the first click on LINE, unknown cell 0 holds the one mine.
    step = ProofStep(Rule.GLOBAL, (total({0}, 1),), mines=frozenset({0}))
    CHECK(LINE, Proof(LINE_CLICK, (step,)), OPENING)
    wrong = ProofStep(Rule.GLOBAL, (total({0}, 0),), safe=frozenset({0}))
    with pytest.raises(ProofError, match="total"):
        CHECK(LINE, Proof(LINE_CLICK, (wrong,)), OPENING)
    omits = ProofStep(Rule.GLOBAL, (total({0, 1}, 1),), safe=frozenset({1}))
    with pytest.raises(ProofError, match="not yet known"):
        CHECK(ONE_TWO_ONE, Proof(ONE_TWO_ONE_CLICK, (omits,)), OPENING)


def test_implication_structure_errors() -> None:
    with pytest.raises(ProofError, match="More than one"):
        check_implication((total({1}, 0), total({1}, 0)), frozenset({1}), frozenset())
    with pytest.raises(ProofError, match="outside"):
        check_implication((clue({1}, 0, 0),), frozenset({2}), frozenset())
    with pytest.raises(ProofError, match="inconsistent"):
        check_implication(
            (clue({1}, 0, 0), clue({1}, 1, 2)), frozenset({1}), frozenset()
        )
    with pytest.raises(ProofError, match="inconsistent"):
        check_implication(
            (clue({1, 2}, 2, 0), total({1, 2}, 1)), frozenset(), frozenset({1})
        )


def test_global_count_implications() -> None:
    # Frontier {1,2}=1 and 3 mines among {1,2,3,4}: off-frontier 3,4 are mines.
    premises: tuple[Constraint, ...] = (clue({1, 2}, 1, 0), total({1, 2, 3, 4}, 3))
    check_implication(premises, frozenset(), frozenset({3, 4}))
    with pytest.raises(ProofError, match="Off-frontier safety"):
        check_implication(premises, frozenset({3}), frozenset())
    # With 1 mine overall the off-frontier cells are safe.
    premises = (clue({1, 2}, 1, 0), total({1, 2, 3, 4}, 1))
    check_implication(premises, frozenset({3, 4}), frozenset())
    with pytest.raises(ProofError, match="Off-frontier mines"):
        check_implication(premises, frozenset(), frozenset({3}))
    # Two regions coupled by the global count decide each other.
    premises = (clue({1, 2}, 1, 0), clue({3, 4}, 1, 5), total({1, 2, 3, 4}, 2))
    with pytest.raises(ProofError, match="Cell 1"):
        check_implication(premises, frozenset({1}), frozenset())
    # A subset inside one connected component.
    premises = (clue({1, 2}, 1, 0), clue({1, 2, 3, 4}, 1, 5), total({1, 2, 3, 4}, 1))
    check_implication(premises, frozenset({3, 4}), frozenset())
