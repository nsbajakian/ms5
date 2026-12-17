"""The move log kept by ``Game`` and its persistence."""

from __future__ import annotations

import json

import pytest

from game import Game, GameStatus, Move, MoveKind, SaveError, dumps, loads
from game.moves import move_from_json, move_to_json
from generator import Level
from tests.fixtures import COIN, COIN_CLICK, ONE_TWO_ONE, ONE_TWO_ONE_CLICK
from tests.game.test_game import fixed, new_game


def test_no_history_before_the_first_click() -> None:
    game = new_game()
    assert game.moves == ()
    assert not game.replayable


def opens(game: Game) -> list[Move]:
    return [m for m in game.moves if m.kind not in (MoveKind.FLAG, MoveKind.UNFLAG)]


def test_reveal_and_chord_are_recorded() -> None:
    game = new_game()
    opened = game.reveal(ONE_TWO_ONE_CLICK, 1.0)
    first = game.moves[0]
    assert (first.kind, first.cell, first.targets) == (MoveKind.REVEAL, 7, (7,))
    assert set(first.opened) == opened
    assert len(first.opened) == len(opened)
    assert first.exploded is None
    assert game.replayable

    game.toggle_flag(0, 0.0)
    assert game.chord(3, 2.0) == {1}
    chord = opens(game)[1]
    assert chord == Move(MoveKind.CHORD, 3, (1,), (1,), None, 1.0)
    assert game.status is GameStatus.WON


def test_actions_that_open_nothing_are_not_recorded() -> None:
    game = new_game()
    game.reveal(ONE_TWO_ONE_CLICK, 1.0)
    game.toggle_flag(1, 0.0)
    game.reveal(1, 2.0)  # flagged
    game.reveal(ONE_TWO_ONE_CLICK, 2.0)  # already open
    for cell in (0, 2):
        game.toggle_flag(cell, 0.0)
    game.chord(4, 3.0)  # three flags for a 2: refused
    assert len(opens(game)) == 1


def test_chord_without_targets_is_not_recorded() -> None:
    game = new_game()
    game.reveal(ONE_TWO_ONE_CLICK, 1.0)
    game.toggle_flag(0, 0.0)
    game.toggle_flag(1, 0.0)
    assert game.chord(3, 2.0) == frozenset()
    assert len(opens(game)) == 1


def test_flags_are_recorded_in_order() -> None:
    game = new_game()
    game.toggle_flag(0, 0.0)  # before the first click
    game.reveal(ONE_TWO_ONE_CLICK, 1.0)
    game.toggle_flag(0, 0.0)
    game.toggle_flag(2, 0.0)
    kinds = [(m.kind, m.cell) for m in game.moves]
    assert kinds == [
        (MoveKind.FLAG, 0),
        (MoveKind.REVEAL, 7),
        (MoveKind.UNFLAG, 0),
        (MoveKind.FLAG, 2),
    ]
    assert game.moves[0] == Move(MoveKind.FLAG, 0, (0,), ())


def test_flags_that_do_nothing_are_not_recorded() -> None:
    game = new_game()
    game.reveal(ONE_TWO_ONE_CLICK, 1.0)
    count = len(game.moves)
    game.toggle_flag(ONE_TWO_ONE_CLICK, 0.0)  # an open cell
    assert len(game.moves) == count


def test_auto_steps_are_recorded() -> None:
    game = new_game()
    game.reveal(ONE_TWO_ONE_CLICK, 1.0)
    while not game.finished:
        game.auto_step(2.0)
    kinds = [move.kind for move in game.moves]
    assert kinds[0] is MoveKind.REVEAL
    assert MoveKind.AUTO in kinds
    assert MoveKind.FLAG in kinds  # the mines the step proved
    opened = [cell for move in game.moves for cell in move.opened]
    assert sorted(opened) == sorted(game.revealed)


def test_a_mine_ends_the_move_and_is_recorded() -> None:
    game = Game(2, 2, 1, lambda click: fixed(COIN, COIN_CLICK))
    game.reveal(COIN_CLICK, 1.0)
    game.reveal(0, 2.0)
    assert game.status is GameStatus.LOST
    assert game.moves[-1] == Move(MoveKind.REVEAL, 0, (0,), (), 0, 1.0)


def test_history_survives_a_save() -> None:
    game = new_game()
    game.reveal(ONE_TWO_ONE_CLICK, 1.0)
    text = dumps(game, 2.0)
    assert json.loads(text)["moves"][0][0] == "reveal"


def _real_game() -> Game:
    game = Game.for_level(Level.BEGINNER, seed=4)
    game.reveal(game.grid.cell(4, 4), 100.0)
    while not game.finished:
        game.auto_step(101.0)
    return game


def test_history_round_trips_through_a_save() -> None:
    game = _real_game()
    restored = loads(dumps(game, 130.0), now=500.0)
    assert restored.moves == game.moves
    assert restored.replayable


def test_saves_without_history_still_load_and_stay_unreplayable() -> None:
    game = Game.for_level(Level.BEGINNER, seed=4)
    game.reveal(game.grid.cell(4, 4), 100.0)
    data = json.loads(dumps(game, 101.0))
    del data["moves"]
    old = loads(json.dumps(data), now=200.0)
    assert old.moves == ()
    assert not old.replayable
    while not old.moves:  # new moves do not make the record complete
        old.auto_step(201.0)
    assert not old.replayable
    assert "moves" not in json.loads(dumps(old, 202.0))


def _tampered(**changes: object) -> str:
    data = json.loads(dumps(_real_game(), 130.0))
    data.update(changes)
    return json.dumps(data)


def test_inconsistent_histories_are_rejected() -> None:
    game = _real_game()
    moves = json.loads(dumps(game, 130.0))["moves"]
    short = moves[:-1]
    with pytest.raises(SaveError, match="opened cells"):
        loads(_tampered(moves=short), now=0.0)
    with pytest.raises(SaveError, match="opened cells"):
        loads(_tampered(moves=[*moves, moves[0]]), now=0.0)
    with pytest.raises(SaveError, match="loss"):
        loads(
            _tampered(moves=[[*moves[0][:4], moves[0][2][0], 0.0], *moves[1:]]), now=0.0
        )
    with pytest.raises(SaveError, match="Malformed"):
        loads(_tampered(moves=["nonsense"]), now=0.0)
    with pytest.raises(SaveError, match="Malformed"):
        loads(_tampered(moves=7), now=0.0)


def test_lost_game_history_round_trips() -> None:
    game = Game.for_level(Level.BEGINNER, seed=4)
    game.reveal(game.grid.cell(4, 4), 100.0)
    assert game.board is not None
    game.reveal(min(game.board.mines), 101.0)
    restored = loads(dumps(game, 102.0), now=0.0)
    assert restored.moves == game.moves
    assert restored.moves[-1].exploded == game.exploded


def test_fixture_board_is_unchanged() -> None:
    assert ONE_TWO_ONE.mines == {0, 2}


def test_every_move_records_its_time_on_the_game_clock() -> None:
    game = new_game()
    game.toggle_flag(0, 50.0)  # before the first click the clock reads 0
    game.reveal(ONE_TWO_ONE_CLICK, 100.0)
    game.toggle_flag(0, 103.5)
    game.toggle_flag(0, 104.0)
    while not game.finished:
        game.auto_step(110.0)
    assert [m.at for m in game.moves[:4]] == [0.0, 0.0, 3.5, 4.0]
    assert all(m.at == 10.0 for m in game.moves[4:])
    assert [move_from_json(move_to_json(m), 9) for m in game.moves] == list(game.moves)
