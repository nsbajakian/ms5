from __future__ import annotations

import json
from pathlib import Path

import pytest

from game import GameStatus, status_line
from game.assists import AssistKind
from game.autosave import read_autosave, write_autosave
from game.history import Mode, Outcome
from game.session import (
    AUTOSAVE_UNREADABLE,
    LADDER,
    PAUSED,
    RESUMED,
)
from game.training import DRILLS, RUNGS
from generator import Level
from solver import Rule
from tests.game.test_session import Harness


def autosaving(tmp_path: Path) -> tuple[Harness, Path]:
    path = tmp_path / "autosave.json"
    return Harness(tmp_path, autosave=path), path


def hidden_safe(h: Harness) -> int:
    game = h.session.game
    board = game.board
    assert board is not None
    return next(
        c for c in game.grid.cells() if c not in game.revealed and not board.is_mine(c)
    )


def lose(h: Harness) -> None:
    game = h.session.game
    board = game.board
    assert board is not None
    mine = next(c for c in game.grid.cells() if board.is_mine(c))
    assert h.session.open_cell(mine)
    h.session.update()


# Pause.


def test_only_a_game_in_progress_pauses(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    assert not session.pause()  # before the first click
    assert not session.resume()
    assert not session.toggle_pause()
    h.first_click()
    assert session.toggle_pause() and session.paused and session.blocked
    assert not session.pause()  # already paused
    assert not session.toggle_pause() and not session.paused
    lose(h)
    assert not session.pause()  # over


def test_pausing_stops_the_clock_and_blocks_play(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    h.first_click()
    game = session.game
    h.clock.now += 5
    assert session.pause()
    h.clock.now += 100
    assert session.status_text() == status_line(game, h.clock.now - 100) + PAUSED
    assert game.elapsed(h.clock.now - 100) == 5
    cell = hidden_safe(h)
    session.overlay = session.flag_check = session.confirm_risky = True
    assert not session.open_cell(cell)
    assert not session.flag_cell(cell)
    assert not session.mark_cell(cell)
    assert not session.cycle_cell(cell)
    assert not session.ask_why_not()
    assert session.why_not(cell) is None
    assert session.hint() is None
    assert session.auto_step() is None
    assert session.probabilities() is None
    assert session.flag_warnings() is None
    assert session.proof() is None
    assert not session.needs_confirmation(cell)
    assert not session.stats.assisted  # pausing is not an assist
    assert session.resume()
    assert game.elapsed(h.clock.now) == 5
    h.clock.now += 1
    assert game.elapsed(h.clock.now) == 6
    assert session.open_cell(cell)


def test_a_new_game_ends_the_pause_and_times_the_old_one(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    h.clock.now += 7
    assert h.session.pause()
    h.clock.now += 50
    assert h.session.new_game()
    assert not h.session.paused
    (record,) = h.session.stats.history.records()
    assert record.outcome is Outcome.ABANDONED and record.seconds == 7


def test_saving_while_paused_keeps_the_paused_time(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    h.clock.now += 3
    assert h.session.pause()
    h.clock.now += 40
    target = tmp_path / "x.ms5.json"
    assert h.session.save(target)
    assert json.loads(target.read_text(encoding="utf-8"))["elapsed"] == 3


def test_the_ghost_stands_still_while_paused(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.win()
    h.session.update()
    assert h.session.new_game()
    h.first_click()
    h.clock.now += 2
    assert h.session.pause()
    before = h.session.ghost()
    h.clock.now += 30
    assert h.session.ghost() == before


# Autosave.


def test_a_game_in_progress_is_autosaved_after_each_move(tmp_path: Path) -> None:
    h, path = autosaving(tmp_path)
    h.session.update()
    assert not path.exists()  # nothing before the first click
    h.first_click()
    h.session.update()
    offer = read_autosave(path)
    assert offer is not None and offer.mode == Mode.of_level(Level.BEGINNER)
    assert offer.moves == h.session.game.moves
    # No move, no write; a forced write brings the time up to date.
    path.unlink()
    h.session.update()
    assert not path.exists()
    h.clock.now += 9
    h.session.autosave(force=True)
    offer = read_autosave(path)
    assert offer is not None and offer.seconds == 9
    h.session.flag_cell(hidden_safe(h))
    h.session.update()
    offer = read_autosave(path)
    assert offer is not None and len(offer.moves or ()) == 2


def test_assists_are_kept_in_the_autosave(tmp_path: Path) -> None:
    h, path = autosaving(tmp_path)
    h.first_click()
    h.session.hint()
    h.session.update()
    offer = read_autosave(path)
    assert offer is not None and offer.assists == {AssistKind.HINT_REGION}


def test_pausing_and_closing_write_the_autosave(tmp_path: Path) -> None:
    h, path = autosaving(tmp_path)
    h.first_click()
    h.clock.now += 4
    assert h.session.pause()
    offer = read_autosave(path)
    assert offer is not None and offer.seconds == 4
    h.clock.now += 60
    h.session.close()
    offer = read_autosave(path)
    assert offer is not None and offer.seconds == 4


@pytest.mark.parametrize("ending", ["win", "loss", "new game"])
def test_the_autosave_goes_once_the_game_is_recorded(
    tmp_path: Path, ending: str
) -> None:
    h, path = autosaving(tmp_path)
    h.first_click()
    h.session.update()
    assert path.exists()
    if ending == "win":
        h.finish()
        h.session.update()
    elif ending == "loss":
        lose(h)
        # Practice after an undo is not autosaved.
        assert h.session.undo()
        h.session.update()
    else:
        assert h.session.new_game()
    assert not path.exists()


def test_nothing_is_written_while_busy(tmp_path: Path) -> None:
    h, path = autosaving(tmp_path)
    assert h.session.open_cell(0)
    h.session.autosave(force=True)
    assert not path.exists()


def test_a_failed_autosave_is_told_once(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("", encoding="utf-8")
    h = Harness(tmp_path, autosave=blocker / "autosave.json")
    h.first_click()
    h.session.update()
    h.session.autosave(force=True)
    failures = [s for s in h.said if s.startswith("The game could not be autosaved")]
    assert len(failures) == 1


# Resuming and declining.


def left_unfinished(tmp_path: Path, start: str = "level") -> Harness:
    # A run that quits with a game in progress.
    h, _ = autosaving(tmp_path)
    if start == "drill":
        assert h.session.start_drill(Rule.ZERO)
    elif start == "ladder":
        assert h.session.start_ladder()
    h.first_click()
    h.session.hint()
    h.clock.now += 11
    h.session.close()
    return h


def test_without_an_autosave_nothing_is_offered(tmp_path: Path) -> None:
    assert Harness(tmp_path).session.saved_game() is None
    h, _ = autosaving(tmp_path)
    assert h.session.saved_game() is None
    assert not h.session.resume_saved()
    assert not h.session.decline_saved()


def test_an_unreadable_autosave_is_discarded(tmp_path: Path) -> None:
    h, path = autosaving(tmp_path)
    path.write_text("{", encoding="utf-8")
    assert h.session.saved_game() is None
    assert h.said[-1] == AUTOSAVE_UNREADABLE
    assert not path.exists()


def test_resuming_continues_the_same_game(tmp_path: Path) -> None:
    old = left_unfinished(tmp_path)
    h, path = autosaving(tmp_path)
    offer = h.session.saved_game()
    assert offer is not None and offer.seconds == 11
    # Until it is answered, the offer's file is not overwritten.
    h.first_click()
    h.session.update()
    assert read_autosave(path) == offer
    assert h.session.new_game()
    assert h.session.resume_saved()
    assert not h.session.resume_saved()  # busy
    assert not h.session.decline_saved()  # busy
    h.clock.now += 30  # regenerating does not count as play
    h.executor.run()
    assert h.session.poll()
    assert h.said[-1] == RESUMED
    game = h.session.game
    assert dict(game.revealed) == dict(old.session.game.revealed)
    assert game.elapsed(h.clock.now) == 11
    stats = h.session.stats
    assert stats.mode == Mode.of_level(Level.BEGINNER)
    assert stats.assists == {AssistKind.HINT_REGION}  # not loaded
    assert h.session.training is None
    # Recorded once, when it ends.
    h.finish()
    h.session.update()
    records = list(stats.history.records())
    # The game played while the offer waited was abandoned for it.
    assert [r.outcome for r in records] == [Outcome.ABANDONED, Outcome.WON]
    assert records[-1].assists == (AssistKind.HINT_REGION,)
    assert not path.exists()


@pytest.mark.parametrize("start", ["drill", "ladder"])
def test_resuming_training_goes_on_training(tmp_path: Path, start: str) -> None:
    left_unfinished(tmp_path, start)
    h, _ = autosaving(tmp_path)
    assert h.session.saved_game() is not None
    assert h.session.resume_saved()
    h.executor.run()
    assert h.session.poll()
    if start == "drill":
        assert h.session.training is DRILLS[Rule.ZERO]
        assert h.session.stats.mode == DRILLS[Rule.ZERO].mode
    else:
        assert h.session.training == LADDER
        assert h.session.stats.mode == RUNGS[0].mode
    assert h.session.stats.level is None


def test_resuming_a_custom_board(tmp_path: Path) -> None:
    old = left_unfinished(tmp_path)
    path = tmp_path / "autosave.json"
    write_autosave(path, old.session.game, old.clock.now, None, ())
    h, _ = autosaving(tmp_path)
    h.session.new_game(Level.EXPERT)
    assert h.session.saved_game() is not None
    assert h.session.resume_saved()
    h.executor.run()
    assert h.session.poll()
    assert h.session.training is None and h.session.stats.mode is None
    assert h.session.level is Level.EXPERT


def test_a_resume_that_no_longer_verifies_is_abandoned(tmp_path: Path) -> None:
    left_unfinished(tmp_path)
    path = tmp_path / "autosave.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["save"]["proof"] = "0" * 64
    path.write_text(json.dumps(data), encoding="utf-8")
    h, _ = autosaving(tmp_path)
    game = h.session.game
    assert h.session.saved_game() is not None
    assert h.session.resume_saved()
    h.executor.run()
    assert h.session.poll()
    assert h.said[-1].startswith("The autosaved game could not be resumed: ")
    assert h.session.game is game
    (record,) = h.session.stats.history.records()
    assert record.outcome is Outcome.ABANDONED
    assert not path.exists()


def test_declining_records_the_game_as_abandoned(tmp_path: Path) -> None:
    old = left_unfinished(tmp_path)
    h, path = autosaving(tmp_path)
    assert h.session.saved_game() is not None
    assert h.session.decline_saved()
    assert not path.exists()
    (record,) = h.session.stats.history.records()
    assert record.outcome is Outcome.ABANDONED and record.seconds == 11
    assert record.assists == (AssistKind.HINT_REGION,)
    assert record.moves == old.session.game.moves
    assert h.session.stats.stats.level(Level.BEGINNER).assisted_played == 1
    assert not h.session.decline_saved()  # answered


def test_declining_a_rung_moves_the_ladder(tmp_path: Path) -> None:
    left_unfinished(tmp_path, "ladder")
    h, _ = autosaving(tmp_path)
    assert h.session.saved_game() is not None
    assert h.session.decline_saved()
    assert h.said[-1] == "One more loss in a row moves you down a rung."


def test_declining_a_custom_board_records_nothing(tmp_path: Path) -> None:
    old = left_unfinished(tmp_path)
    path = tmp_path / "autosave.json"
    write_autosave(path, old.session.game, old.clock.now, None, ())
    h, _ = autosaving(tmp_path)
    assert h.session.saved_game() is not None
    assert h.session.decline_saved()
    assert list(h.session.stats.history.records()) == []
    assert not path.exists()
    assert h.session.game.status is GameStatus.READY
