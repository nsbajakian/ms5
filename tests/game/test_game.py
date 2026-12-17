from __future__ import annotations

import pytest

from board import Board, OpeningPolicy
from game import Game, GameStatus, Hint
from generator import (
    Difficulty,
    GeneratedBoard,
    GenerationRequest,
    GenerationStats,
    Level,
)
from solver import Proof, Rule, Tier
from tests.fixtures import ONE_TWO_ONE, ONE_TWO_ONE_CLICK


def fixed(board: Board, click: int = ONE_TWO_ONE_CLICK) -> GeneratedBoard:
    grid = board.grid
    request = GenerationRequest(
        grid.width,
        grid.height,
        board.mine_count,
        click,
        Difficulty(Tier.T1),
        policy=OpeningPolicy.SAFE_CELL,
    )
    return GeneratedBoard(
        request, board, Proof(click, ()), (), GenerationStats(0, 0, 0, 0.0)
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
    assert game.toggle_flag(0, 0.0)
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
    assert not game.toggle_flag(1, 0.0)
    assert game.chord(3, 4.0) == frozenset()


def test_flags() -> None:
    game = new_game()
    game.reveal(7, 0.0)
    assert not game.toggle_flag(7, 0.0)
    assert game.toggle_flag(1, 0.0)
    assert not game.toggle_flag(1, 0.0)
    assert game.flags == frozenset()


def test_chord() -> None:
    game = new_game()
    game.reveal(7, 0.0)
    game.toggle_flag(0, 0.0)
    assert game.chord(4, 1.0) == frozenset()  # clue 2, one flag
    assert game.chord(1, 1.0) == frozenset()  # not opened
    assert game.chord(3, 1.0) == {1}
    assert game.status is GameStatus.WON


def test_chord_on_a_wrong_flag_loses() -> None:
    game = new_game()
    game.reveal(7, 0.0)
    game.toggle_flag(1, 0.0)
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


def test_hints_and_auto_step() -> None:
    game = new_game()
    assert game.hint() == Hint(None, None, frozenset())
    game.reveal(7, 0.0)
    game.toggle_flag(1, 0.0)  # wrong
    hint = game.hint()
    assert hint.step is not None and hint.explanation is not None
    assert hint.step.rule is Rule.SUBSET
    assert hint.wrong_flags == {1}
    played = game.auto_step(1.0)
    assert played.step is not None
    assert played.step.mines <= game.flags
    while not game.finished:
        assert game.auto_step(2.0).step is not None
    assert game.status is GameStatus.WON
    assert game.auto_step(3.0).step is None


def test_hint_skips_mines_already_flagged() -> None:
    game = new_game()
    game.reveal(7, 0.0)
    game.toggle_flag(0, 0.0)
    game.toggle_flag(2, 0.0)
    hint = game.hint()
    assert hint.step is not None
    assert (hint.step.rule, hint.step.safe) == (Rule.ZERO, {1})


def test_hint_reports_wrong_flags_when_stuck() -> None:
    from tests.fixtures import COIN, COIN_CLICK

    game = Game(2, 2, 1, lambda click: fixed(COIN, COIN_CLICK))
    game.reveal(COIN_CLICK, 0.0)
    game.toggle_flag(1, 0.0)
    assert game.hint() == Hint(None, None, frozenset({1}))
    assert game.auto_step(1.0).step is None


@pytest.mark.parametrize("level", list(Level))
def test_following_hints_alone_wins(level: Level) -> None:
    for seed in range(2):
        game = Game.for_level(level, seed=seed)
        grid = game.grid
        game.reveal(grid.cell(grid.width // 2, grid.height // 2), 0.0)
        while not game.finished:
            assert game.auto_step(1.0).step is not None
        assert game.status is GameStatus.WON


def test_marks_are_a_third_state_that_excludes_flags() -> None:
    game = new_game()
    assert game.toggle_mark(1, 0.0)
    assert game.marks == {1}
    assert game.toggle_flag(1, 1.0)  # flagging takes the mark away
    assert game.marks == frozenset() and game.flags == {1}
    assert game.toggle_mark(1, 2.0)  # marking takes the flag away
    assert game.marks == {1} and game.flags == frozenset()
    assert game.mines_left == 2
    assert not game.toggle_mark(1, 3.0)
    assert [m.kind.value for m in game.moves] == [
        "mark",
        "unmark",
        "flag",
        "unflag",
        "mark",
        "unmark",
    ]
    assert all(m.opened == () and m.targets == (m.cell,) for m in game.moves)
    assert [m.at for m in game.moves] == [0.0] * 6  # before the first click


def test_cycle_goes_hidden_flag_mark_hidden() -> None:
    game = new_game()
    game.cycle(1, 0.0)
    assert game.flags == {1} and not game.marks
    game.cycle(1, 0.0)
    assert game.marks == {1} and not game.flags
    game.cycle(1, 0.0)
    assert not game.marks and not game.flags


def test_marks_cascade_away_and_blocked_when_open() -> None:
    game = new_game()
    game.toggle_mark(7, 0.0)
    game.reveal(8, 1.0)  # the cascade opens the marked cell
    assert game.marks == frozenset()
    assert not game.toggle_mark(7, 2.0)  # already open
    game.cycle(7, 2.0)
    assert game.moves[-1].kind.value == "reveal"


def test_chord_opens_a_marked_neighbor_and_clears_its_mark() -> None:
    game = new_game()
    game.reveal(7, 0.0)
    game.toggle_flag(0, 0.0)
    game.toggle_mark(1, 0.0)
    assert game.mines_left == 1  # marks never touch the counter
    assert game.chord(3, 1.0) == frozenset({1})
    assert game.marks == frozenset()


def test_the_mark_cycle_goes_mark_note_hidden() -> None:
    game = new_game()
    game.toggle_flag(1, 0.0)
    game.cycle_mark(1, 0.0)  # a flag gives way to a mark
    assert game.marks == {1} and not game.flags and not game.notes
    game.cycle_mark(1, 0.0)
    assert game.notes == {1} and not game.marks
    assert game.mines_left == 2  # notes never touch the counter
    game.cycle_mark(1, 0.0)
    assert not game.notes and not game.marks
    assert [m.kind.value for m in game.moves] == [
        "flag",
        "unflag",
        "mark",
        "unmark",
        "note",
        "unnote",
    ]


def test_a_flag_or_mark_replaces_a_note() -> None:
    game = new_game()
    game.cycle_mark(1, 0.0)
    game.cycle_mark(1, 0.0)
    assert game.toggle_flag(1, 0.0)
    assert game.flags == {1} and not game.notes
    game.toggle_flag(1, 0.0)
    game.cycle_mark(1, 0.0)
    game.cycle_mark(1, 0.0)
    assert game.toggle_mark(1, 0.0)
    assert game.marks == {1} and not game.notes


def test_notes_cascade_away_and_open_cells_take_none() -> None:
    game = new_game()
    game.cycle_mark(7, 0.0)
    game.cycle_mark(7, 0.0)
    game.reveal(8, 1.0)  # the cascade opens the noted cell
    assert game.notes == frozenset()
    count = len(game.moves)
    game.cycle_mark(7, 2.0)
    assert len(game.moves) == count
