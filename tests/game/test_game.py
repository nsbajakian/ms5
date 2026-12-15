from __future__ import annotations

from board import Board
from game import Game, GameStatus
from generator import (
    Difficulty,
    GeneratedBoard,
    GenerationRequest,
    GenerationStats,
    Level,
)
from solver import Proof, Tier
from tests.fixtures import ONE_TWO_ONE, ONE_TWO_ONE_CLICK


def fixed(board: Board) -> GeneratedBoard:
    grid = board.grid
    request = GenerationRequest(
        grid.width,
        grid.height,
        board.mine_count,
        ONE_TWO_ONE_CLICK,
        Difficulty(Tier.T1),
    )
    return GeneratedBoard(
        request, board, Proof(ONE_TWO_ONE_CLICK, ()), (), GenerationStats(0, 0, 0, 0.0)
    )


def new_game() -> Game:
    return Game(3, 3, 2, lambda click: fixed(ONE_TWO_ONE))


def test_ready_state() -> None:
    game = new_game()
    assert game.status is GameStatus.READY
    assert game.board is None
    assert game.generated is None
    assert game.elapsed(5.0) == 0.0
    assert game.mines_left == 2
    assert game.chord(4, 0.0) == frozenset()


def test_first_reveal_generates_and_cascades() -> None:
    game = new_game()
    assert game.toggle_flag(0)
    assert game.reveal(0, 1.0) == frozenset()  # flagged cells are not opened
    opened = game.reveal(7, 1.0)
    assert opened == {3, 4, 5, 6, 7, 8}
    assert game.status is GameStatus.PLAYING
    assert game.board is ONE_TWO_ONE
    assert game.generated is not None
    assert dict(game.revealed) == {3: 1, 4: 2, 5: 1, 6: 0, 7: 0, 8: 0}
    assert game.reveal(7, 2.0) == frozenset()
    assert game.elapsed(4.0) == 3.0
    assert dict(game.knowledge().revealed) == dict(game.revealed)
    assert game.mines_left == 1


def test_win_flags_every_mine_and_freezes_time() -> None:
    game = new_game()
    game.reveal(7, 0.0)
    game.reveal(1, 10.0)
    assert game.status is GameStatus.WON
    assert game.finished
    assert game.flags == {0, 2}
    assert game.mines_left == 0
    assert game.elapsed(99.0) == 10.0


def test_loss_ends_the_game() -> None:
    game = new_game()
    game.reveal(7, 0.0)
    assert game.reveal(0, 3.0) == frozenset()
    assert game.status is GameStatus.LOST
    assert game.exploded == 0
    assert game.elapsed(50.0) == 3.0
    assert game.reveal(1, 4.0) == frozenset()
    assert not game.toggle_flag(1)
    assert game.chord(3, 4.0) == frozenset()


def test_flags() -> None:
    game = new_game()
    game.reveal(7, 0.0)
    assert not game.toggle_flag(7)
    assert game.toggle_flag(1)
    assert not game.toggle_flag(1)
    assert game.flags == frozenset()


def test_chord() -> None:
    game = new_game()
    game.reveal(7, 0.0)
    game.toggle_flag(0)
    assert game.chord(4, 1.0) == frozenset()  # clue 2, one flag
    assert game.chord(1, 1.0) == frozenset()  # not opened
    assert game.chord(3, 1.0) == {1}
    assert game.status is GameStatus.WON


def test_chord_on_a_wrong_flag_loses() -> None:
    game = new_game()
    game.reveal(7, 0.0)
    game.toggle_flag(1)
    game.chord(3, 1.0)
    assert game.status is GameStatus.LOST
    assert game.exploded == 0


def test_for_level_generates_a_preset_board() -> None:
    game = Game.for_level(Level.BEGINNER, seed=1)
    center = game.grid.cell(4, 4)
    game.reveal(center, 0.0)
    assert game.board is not None
    assert game.board.mine_count == 10
    assert game.revealed[center] == 0
