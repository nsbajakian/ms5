from __future__ import annotations

import json

import pytest

from game import Game, GameStatus, SaveError, dumps, loads
from generator import Difficulty, GeneratedBoard, GenerationRequest, Generator, Level
from solver import Rule, Tier


def _started(level: Level = Level.BEGINNER, seed: int = 4) -> Game:
    game = Game.for_level(level, seed=seed)
    grid = game.grid
    game.reveal(grid.cell(grid.width // 2, grid.height // 2), 100.0)
    return game


def test_round_trip_in_progress() -> None:
    game = _started()
    hidden = next(c for c in game.grid.cells() if c not in game.revealed)
    game.toggle_flag(hidden, 101.0)
    restored = loads(dumps(game, 130.0), now=500.0)
    assert restored.status is GameStatus.PLAYING
    assert dict(restored.revealed) == dict(game.revealed)
    assert restored.flags == game.flags
    assert restored.board == game.board
    assert restored.elapsed(510.0) == pytest.approx(40.0)
    assert restored.hint().step is not None


def test_round_trip_finished_games() -> None:
    lost = _started()
    assert lost.board is not None
    mine = min(lost.board.mines)
    lost.reveal(mine, 110.0)
    restored = loads(dumps(lost, 200.0), now=300.0)
    assert restored.status is GameStatus.LOST
    assert restored.exploded == mine
    assert restored.elapsed(999.0) == pytest.approx(10.0)

    won = _started()
    while not won.finished:
        won.auto_step(120.0)
    assert loads(dumps(won, 130.0), now=0.0).status is GameStatus.WON


def test_nothing_to_save_before_start() -> None:
    with pytest.raises(SaveError, match="first click"):
        dumps(Game.for_level(Level.BEGINNER), 0.0)


def _tampered(**changes: object) -> str:
    data = json.loads(dumps(_started(), 101.0))
    data.update(changes)
    return json.dumps(data)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"version": 99}, "version"),
        ({"layout": [0]}, "layout"),
        ({"proof": "0" * 64}, "proof"),
        ({"status": "ready"}, "already started"),
        ({"flags": [-1]}, "flags"),
        ({"status": "lost"}, "loss"),
        ({"request": "nonsense"}, "Malformed"),
    ],
)
def test_tampered_saves_are_rejected(changes: dict[str, object], message: str) -> None:
    with pytest.raises(SaveError, match=message):
        loads(_tampered(**changes), now=0.0)


def test_mine_in_opened_cells_is_rejected() -> None:
    data = json.loads(dumps(_started(), 101.0))
    data["revealed"].append(data["layout"][0])
    with pytest.raises(SaveError, match="mine"):
        loads(json.dumps(data), now=0.0)


def test_restored_games_never_generate() -> None:
    game = loads(dumps(_started(), 101.0), now=0.0)
    with pytest.raises(AssertionError):
        game._factory(0)


def test_round_trip_keeps_difficulty_maxima() -> None:
    game = _started(Level.INTERMEDIATE, seed=2)
    data = json.loads(dumps(game, 101.0))
    assert data["request"]["difficulty"]["max_top_steps"] == 7
    assert data["request"]["difficulty"]["max_overlap"] == 1
    restored = loads(json.dumps(data), now=0.0)
    assert restored.board == game.board
    original, generated = game.generated, restored.generated
    assert original is not None and generated is not None
    assert generated.request.difficulty == original.request.difficulty


def test_round_trip_keeps_the_focus_rule() -> None:
    difficulty = Difficulty(Tier.T0, focus=Rule.ZERO, min_focus_steps=1)

    def factory(click: int) -> GeneratedBoard:
        return Generator().generate(GenerationRequest(9, 9, 10, click, difficulty))

    game = Game(9, 9, 10, factory)
    game.reveal(40, 100.0)
    data = json.loads(dumps(game, 101.0))
    assert data["request"]["difficulty"]["focus"] == "Zero"
    assert data["request"]["difficulty"]["min_focus_steps"] == 1
    generated = loads(json.dumps(data), now=0.0).generated
    assert generated is not None and generated.request.difficulty == difficulty


def test_saves_without_maxima_omit_them() -> None:
    data = json.loads(dumps(_started(), 101.0))
    assert set(data["request"]["difficulty"]) == {
        "max_tier",
        "min_top_steps",
        "min_overlap",
    }


def test_loading_time_does_not_count_as_play() -> None:
    game = _started()
    hidden = next(c for c in game.grid.cells() if c not in game.revealed)
    game.toggle_flag(hidden, 101.0)
    text = dumps(game, 130.0)  # 30 s played
    restored = loads(text, now=500.0)  # loading started at t=500...
    restored.resume_clock(500.0, 504.5)  # ...and took 4.5 s
    assert restored.elapsed(504.5) == pytest.approx(30.0)
    assert restored.elapsed(510.5) == pytest.approx(36.0)


def test_resume_clock_keeps_finished_games_frozen() -> None:
    lost = _started()
    assert lost.board is not None
    lost.reveal(min(lost.board.mines), 110.0)
    restored = loads(dumps(lost, 200.0), now=300.0)
    restored.resume_clock(300.0, 302.0)
    assert restored.elapsed(999.0) == pytest.approx(10.0)
    with pytest.raises(ValueError, match="before"):
        restored.resume_clock(5.0, 4.0)


def test_resume_clock_before_the_first_click_is_a_no_op() -> None:
    game = Game.for_level(Level.BEGINNER)
    game.resume_clock(1.0, 2.0)
    assert game.elapsed(10.0) == 0.0


def test_a_mismatch_is_not_reported_as_malformed() -> None:
    with pytest.raises(SaveError) as caught:
        loads(_tampered(layout=[0]), now=0.0)
    assert not str(caught.value).startswith("Malformed")


def test_marks_come_back_from_the_recorded_moves() -> None:
    game = _started()
    hidden = [c for c in game.grid.cells() if c not in game.revealed]
    game.toggle_mark(hidden[0], 101.0)
    game.toggle_mark(hidden[1], 101.0)
    game.toggle_flag(hidden[1], 102.0)  # takes the mark away
    restored = loads(dumps(game, 130.0), now=500.0)
    assert restored.marks == {hidden[0]} == game.marks
    assert restored.flags == {hidden[1]}
    assert "mark" in json.loads(dumps(game, 130.0))["moves"][1][0]


def test_marks_and_notes_survive_a_save() -> None:
    game = _started()
    hidden = [c for c in game.grid.cells() if c not in game.revealed][:2]
    game.cycle_mark(hidden[0], 120.0)
    game.cycle_mark(hidden[1], 120.0)
    game.cycle_mark(hidden[1], 120.0)
    restored = loads(dumps(game, 130.0), now=500.0)
    assert restored.marks == {hidden[0]}
    assert restored.notes == {hidden[1]}
