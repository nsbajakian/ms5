from __future__ import annotations

from pathlib import Path

from game import GameStatus
from game.autosave import write_autosave
from game.custom import VerifiedBoard, verify
from game.history import Mode, ModeKind, Outcome
from game.session import RESUMED, START_HERE
from generator import Level
from tests.game.test_custom import GLOBAL, SIMPLE
from tests.game.test_pause_autosave import autosaving
from tests.game.test_session import Harness

# SIMPLE is won by its first click; GLOBAL needs one Global step.
MODE = Mode(ModeKind.CUSTOM, "Global")


def custom(h: Harness) -> None:
    assert h.session.start_custom(verify(GLOBAL))


def start(h: Harness) -> None:
    assert h.session.open_cell(GLOBAL.first_click)
    h.executor.run()
    assert h.session.poll()


def test_a_custom_board_is_played_as_its_own_mode(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    custom(h)
    assert session.course == "Custom: Global"
    assert session.stats.mode == MODE and session.stats.level is None
    assert h.said[-1] == (
        f"Custom board Global: 6 by 4 with 1 mine. {START_HERE} "
        "New Game plays it again."
    )
    game = session.game
    assert game.start_cell == GLOBAL.first_click
    assert not session.open_cell(0)
    assert h.said[-1] == START_HERE
    assert not session.busy and game.status is GameStatus.READY
    start(h)
    assert game.status is GameStatus.PLAYING
    h.finish()
    session.update()
    (record,) = session.stats.history.records()
    assert record.mode == MODE and record.level is None
    assert record.outcome is Outcome.WON and not record.assisted
    assert record.board is not None and record.board.mines == (13,)
    assert session.stats.stats.level(Level.BEGINNER).played == 0
    assert session.stats.bests.get(MODE.key) is not None


def test_new_game_plays_the_board_again(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    custom(h)
    first = h.session.game
    assert h.session.new_game()
    again = h.session.game
    assert again is not first and again.custom == first.custom
    assert h.session.stats.mode == MODE
    assert h.session.start_custom(verify(SIMPLE))
    assert h.said[-1].startswith("Custom board Simple: 5 by 5 with 2 mines.")
    assert h.session.new_game(Level.EXPERT)
    assert h.session.training is None and h.session.course is None
    assert h.session.game.custom is None


def test_starting_is_refused_while_busy(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert h.session.open_cell(0)
    assert not h.session.start_custom(verify(SIMPLE))
    assert h.session.training is None


def test_a_loaded_custom_game_keeps_its_mode(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    custom(h)
    start(h)
    path = tmp_path / "game.ms5.json"
    assert h.session.save(path)
    assert h.session.new_game(Level.BEGINNER)
    assert h.session.load(path)
    h.executor.run()
    assert h.session.poll()
    assert h.said[-1] == "Game loaded."
    assert isinstance(h.session.training, VerifiedBoard)
    assert h.session.training.board == GLOBAL
    assert h.session.stats.mode == MODE and h.session.stats.assisted
    assert h.session.level is Level.BEGINNER  # unchanged


def test_a_custom_game_resumes_as_the_same_game(tmp_path: Path) -> None:
    old, path = autosaving(tmp_path)
    assert old.session.start_custom(verify(GLOBAL))
    assert old.session.open_cell(GLOBAL.first_click)
    old.executor.run()
    assert old.session.poll()
    old.clock.now += 7
    old.session.close()
    assert path.exists()
    h, _ = autosaving(tmp_path)
    offer = h.session.saved_game()
    assert offer is not None and offer.mode == GLOBAL.mode
    assert offer.describe().startswith("An unfinished game of the custom board Global")
    assert h.session.resume_saved()
    h.executor.run()
    assert h.session.poll()
    assert h.said[-1] == RESUMED
    assert isinstance(h.session.training, VerifiedBoard)
    assert h.session.training.board == GLOBAL
    assert h.session.stats.mode == GLOBAL.mode and not h.session.stats.assisted
    assert h.session.course == "Custom: Global"
    h.finish()
    h.session.update()
    (record,) = h.session.stats.history.records()
    assert record.mode == GLOBAL.mode and record.outcome is Outcome.WON


def test_declining_a_custom_game_records_it_under_its_mode(tmp_path: Path) -> None:
    old, path = autosaving(tmp_path)
    custom(old)
    start(old)
    write_autosave(path, old.session.game, old.clock.now + 3, MODE, ())
    h, _ = autosaving(tmp_path)
    assert h.session.saved_game() is not None
    assert h.session.decline_saved()
    (record,) = h.session.stats.history.records()
    assert record.mode == MODE and record.outcome is Outcome.ABANDONED
