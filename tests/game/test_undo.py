"""Taking back a losing move: the game, its save, its replay and its records."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from game import (
    Game,
    GameStatus,
    Move,
    MoveKind,
    ReplayAnalyzer,
    ReplayBoard,
    SaveError,
    Verdict,
    dumps,
    loads,
    narrate,
    narrate_summary,
    summarize,
)
from game.moves import move_from_json, move_to_json, opened_cells
from game.session import UNDONE
from generator import Level
from tests.fixtures import COIN, COIN_CLICK
from tests.game.test_replay import flagged, play
from tests.game.test_session import Harness


def lost_by_chord() -> Game:
    # A wrong flag on 1; the chord opens 2 and then hits the mine at 0.
    game = flagged(COIN, COIN_CLICK, ("flag", 1))
    game.chord(COIN_CLICK, 3.0)
    assert game.status is GameStatus.LOST
    return game


def test_undo_takes_back_everything_the_losing_move_did() -> None:
    game = lost_by_chord()
    assert game.moves[-1].opened == (2,)
    assert game.can_undo
    assert game.undo(10.0)
    assert game.status is GameStatus.PLAYING
    assert game.exploded is None
    assert set(game.revealed) == {COIN_CLICK}
    assert game.flags == {1}
    assert game.moves[-1] == Move(MoveKind.UNDO, 0, (0,), (), None, game.moves[-2].at)
    assert game.moves[-2].exploded == 0  # the record keeps the losing move
    assert game.replayable
    assert opened_cells(game.moves) == [COIN_CLICK]


def test_time_on_the_loss_screen_does_not_count() -> None:
    game = play(COIN, COIN_CLICK, 0)  # first click at 1.0, lost at 2.0
    assert game.undo(50.0)
    assert game.elapsed(53.0) == 4.0


def test_only_a_loss_can_be_undone() -> None:
    game = play(COIN, COIN_CLICK)
    assert not game.can_undo
    assert not game.undo(5.0)
    game.reveal(1, 5.0)
    game.reveal(2, 5.0)
    assert game.status is GameStatus.WON
    assert not game.can_undo


def test_a_loss_loaded_without_a_history_cannot_be_undone() -> None:
    game = Game.for_level(Level.BEGINNER, seed=4)
    game.reveal(game.grid.cell(4, 4), 100.0)
    assert game.board is not None
    game.reveal(min(game.board.mines), 101.0)
    data = json.loads(dumps(game, 102.0))
    del data["moves"]
    old = loads(json.dumps(data), now=200.0)
    assert old.status is GameStatus.LOST
    assert not old.can_undo


def undone_beginner() -> Game:
    game = Game.for_level(Level.BEGINNER, seed=4)
    game.reveal(game.grid.cell(4, 4), 100.0)
    assert game.board is not None
    game.reveal(min(game.board.mines), 101.0)
    assert game.undo(102.0)
    return game


def test_undone_games_round_trip_through_a_save() -> None:
    game = undone_beginner()
    restored = loads(dumps(game, 103.0), now=500.0)
    assert restored.status is GameStatus.PLAYING
    assert restored.moves == game.moves
    assert dict(restored.revealed) == dict(game.revealed)
    # Lose again, undo again, then win: every loss stays in the record.
    assert restored.board is not None
    restored.reveal(max(restored.board.mines), 501.0)
    assert loads(dumps(restored, 502.0), now=600.0).status is GameStatus.LOST
    assert restored.undo(503.0)
    while not restored.finished:
        restored.auto_step(504.0)
    won = loads(dumps(restored, 505.0), now=700.0)
    assert won.status is GameStatus.WON
    assert [m.kind for m in won.moves].count(MoveKind.UNDO) == 2


@pytest.mark.parametrize(
    ("keep", "mine", "message"),
    [
        (0, 0, "follow a loss"),  # nothing before it
        (1, 0, "follow a loss"),  # the first click did not lose
        (2, 1, "follow a loss"),  # not the mine that was hit
    ],
)
def test_a_saved_undo_must_follow_its_loss(keep: int, mine: int, message: str) -> None:
    game = undone_beginner()
    assert game.board is not None
    data = json.loads(dumps(game, 103.0))
    cell = sorted(game.board.mines)[mine]
    undo = move_to_json(Move(MoveKind.UNDO, cell, (cell,), ()))
    data["moves"] = [*data["moves"][:keep], undo]
    with pytest.raises(SaveError, match=message):
        loads(json.dumps(data), now=0.0)


def test_a_saved_loss_must_be_undone_or_final() -> None:
    game = undone_beginner()
    data = json.loads(dumps(game, 103.0))
    data["moves"] = data["moves"][:-1]  # the loss, but the game is in progress
    with pytest.raises(SaveError, match="loss"):
        loads(json.dumps(data), now=0.0)


@pytest.mark.parametrize(
    "data",
    [
        ["undo", 0, [0, 1], [], None, 0.0],
        ["undo", 0, [0], [1], None, 0.0],
        ["undo", 0, [0], [], 0, 0.0],
    ],
)
def test_malformed_undos_are_rejected(data: list[object]) -> None:
    with pytest.raises(ValueError, match="undo"):
        move_from_json(data, 9)


def test_replay_shows_the_loss_and_the_undo() -> None:
    game = lost_by_chord()
    game.undo(4.0)
    game.toggle_flag(1, 0.0)  # the wrong flag stayed
    game.reveal(1, 5.0)
    game.reveal(2, 5.0)
    assert game.status is GameStatus.WON and game.board is not None
    result = list(ReplayAnalyzer(game.board, game.moves).analyze_all())
    chord, undo, after = result[2], result[3], result[5]
    assert chord.move.exploded == 0
    assert undo.verdict is Verdict.RETRACTED
    assert narrate(undo, COIN.grid) == "Move 4: undid the losing move."
    assert after.verdict is Verdict.GUESS  # judged without what was taken back
    summary = summarize(result)
    assert summary.undone == 1
    assert summary.fatal is None
    assert summary.moves == 4  # the undone move included
    text = narrate_summary(summary)
    assert "Losing moves undone: 1." in text
    assert "ended on move" not in text

    board = ReplayBoard(game.board, game.moves)
    board.show(3)  # just after the chord
    assert board.exploded == 0
    assert set(board.revealed) == {2, COIN_CLICK}
    assert not board.finished
    board.show(4)  # undone
    assert board.exploded is None
    assert set(board.revealed) == {COIN_CLICK}
    board.show(board.length)
    assert set(board.revealed) == {1, 2, COIN_CLICK}


def lose(h: Harness) -> int:
    h.first_click()
    board = h.session.game.board
    assert board is not None
    mine = min(board.mines)
    h.session.open_cell(mine)
    return mine


def test_undo_keeps_the_loss_and_records_nothing_more(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    assert not session.can_undo
    assert not session.undo()
    lose(h)
    assert session.can_undo
    # Not yet recorded by the UI: undo records it before reopening the game.
    assert session.undo()
    assert h.said[-1] == UNDONE
    assert session.game.status is GameStatus.PLAYING
    assert session.stats.assisted
    assert not session.can_undo
    h.finish()
    assert session.game.status is GameStatus.WON
    session.update()
    session.new_game()
    entry = session.stats.stats.level(Level.BEGINNER)
    assert (entry.played, entry.lost, entry.won, entry.abandoned) == (1, 1, 0, 0)
    assert (entry.assisted_played, entry.assisted_won) == (0, 0)
    assert entry.best_time is None and session.notice == ""


def test_undo_waits_for_background_work(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    lose(h)
    target = tmp_path / "lost.ms5.json"
    assert h.session.save(target)
    assert h.session.load(target)
    assert not h.session.can_undo
    assert not h.session.undo()
    h.executor.run()
    assert h.session.poll()
    assert h.session.undo()  # a loaded loss can be practiced too


def test_undo_discards_the_cached_probabilities(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    session.overlay = True
    h.first_click()
    before = session.probabilities()
    board = session.game.board
    assert board is not None
    session.open_cell(min(board.mines))
    session.undo()
    after = session.probabilities()
    assert after is not before
    assert after == session.probabilities()
