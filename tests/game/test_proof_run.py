from __future__ import annotations

from board import Grid
from game import Game, Move, MoveKind
from game.proof_run import (
    OrderDifference,
    ProofBoard,
    describe_difference,
    differences,
    player_stages,
    proof_cells_at,
    proof_stages,
    ranks,
)
from generator import Level
from solver import Oracle, Proof, Solver
from tests.fixtures import ONE_TWO_ONE, ONE_TWO_ONE_CLICK


def _proof() -> Proof:
    oracle = Oracle(ONE_TWO_ONE)
    result = Solver().solve(oracle.start(ONE_TWO_ONE_CLICK), oracle)
    return Proof(ONE_TWO_ONE_CLICK, result.steps)


def _real_game() -> Game:
    game = Game.for_level(Level.BEGINNER, seed=4)
    game.reveal(game.grid.cell(4, 4), 100.0)
    return game


def test_the_proof_opens_every_safe_cell_once() -> None:
    stages = proof_stages(ONE_TWO_ONE, _proof())
    assert set(stages[0]) == {3, 4, 5, 6, 7, 8}
    opened = [c for stage in stages for c in stage]
    assert sorted(opened) == [1, 3, 4, 5, 6, 7, 8]


def test_a_real_proof_covers_the_whole_board() -> None:
    game = _real_game()
    board, generated = game.board, game.generated
    assert board is not None and generated is not None
    stages = proof_stages(board, generated.proof)
    opened = [c for stage in stages for c in stage]
    safe = {c for c in board.grid.cells() if not board.is_mine(c)}
    assert len(opened) == len(set(opened)) and set(opened) == safe
    assert set(stages[0]) == set(game.revealed)


def test_player_stages_follow_the_moves_and_undos() -> None:
    moves = (
        Move(MoveKind.REVEAL, 7, (7,), (6, 7), None, 0.0),
        Move(MoveKind.FLAG, 0, (0,), (), None, 1.0),
        Move(MoveKind.CHORD, 4, (3, 5), (3, 5), 3, 2.0),
        Move(MoveKind.UNDO, 3, (3,), (), None, 3.0),
        Move(MoveKind.REVEAL, 1, (1,), (1,), None, 4.0),
        Move(MoveKind.REVEAL, 8, (8,), (), 8, 5.0),
        Move(MoveKind.UNDO, 8, (8,), (), None, 6.0),
    )
    assert player_stages(moves) == ((6, 7), (1,))


def test_ranks_and_the_level_board() -> None:
    stages = ((0, 1), (2,), (3,))
    assert dict(ranks(stages, 4)) == {0: 0.5, 1: 0.5, 2: 0.75, 3: 1.0}
    assert proof_cells_at(stages, 3) == (0, 1, 2)
    assert proof_cells_at(stages, 99) == (0, 1, 2, 3)
    assert proof_cells_at(stages, -1) == ()


def test_the_proof_board_shows_the_proofs_first_cells() -> None:
    stages = proof_stages(ONE_TWO_ONE, _proof())
    view = ProofBoard(ONE_TWO_ONE, stages)
    assert dict(view.revealed) == {}
    view.show(len(stages[0]))
    assert set(view.revealed) == set(stages[0])
    assert view.revealed[stages[0][0]] == ONE_TWO_ONE.clue(stages[0][0])
    assert view.grid == ONE_TWO_ONE.grid and view.board is ONE_TWO_ONE
    assert view.flags == frozenset()
    assert view.marks == frozenset()
    assert view.notes == frozenset()
    assert view.exploded is None and not view.finished


def test_the_same_order_has_no_differences() -> None:
    stages = ((0,), (1,), (2,), (3,))
    assert differences(Grid(4, 1), stages, stages) == ()


def test_regions_opened_much_earlier_or_later_are_listed() -> None:
    grid = Grid(8, 1)
    proof = tuple((c,) for c in range(8))
    # The player opens cells 0-1 last and cells 6-7 first.
    yours = ((6,), (7,), (2,), (3,), (4,), (5,), (0,), (1,))
    result = differences(grid, yours, proof)
    assert [r.cells for r in result] == [(0, 1), (6, 7)]
    assert result[0].later and not result[1].later
    assert result[0].shift == 0.75 and result[1].shift == -0.75
    assert differences(grid, yours, proof, limit=1) == result[:1]
    assert differences(grid, yours, proof, threshold=0.9) == ()


def test_a_lost_game_is_compared_on_the_cells_it_opened() -> None:
    grid = Grid(4, 1)
    proof = ((0,), (1,), (2,), (3,))
    assert differences(grid, ((3,),), proof) == (OrderDifference((3,), -0.75),)


def test_neighbors_that_shift_in_opposite_directions_are_two_regions() -> None:
    grid = Grid(4, 1)
    proof = ((0,), (1,), (2,), (3,))
    yours = ((1,), (0,), (3,), (2,))
    result = differences(grid, yours, proof, threshold=0.25)
    assert [(r.cells, r.later) for r in result] == [
        ((0,), True),
        ((1,), False),
        ((2,), True),
        ((3,), False),
    ]


def test_describe_difference() -> None:
    grid = Grid(8, 1)
    later = OrderDifference((0, 1), 0.75)
    assert describe_difference(later, grid) == (
        "2 cells from (1, 1): opened 75% of the board later than the proof"
    )
    earlier = OrderDifference((6,), -0.25)
    assert describe_difference(earlier, grid) == (
        "1 cell from (7, 1): opened 25% of the board earlier than the proof"
    )
