"""Level games played without chording, in their own mode."""

from __future__ import annotations

from pathlib import Path

from game import GameStatus, Mode, ModeKind, Outcome
from game.autosave import read_autosave
from game.session import NO_CHORDING, RESUMED
from game.skills import mode_label
from generator import Level
from solver import Rule
from tests.game.test_pause_autosave import autosaving
from tests.game.test_session import Harness

NO_CHORD = Mode.without_chords(Level.BEGINNER)


def chordable(h: Harness) -> int:
    # An opened number whose flags match its clue, with hidden neighbors.
    game = h.session.game
    board = game.board
    assert board is not None
    for cell, clue in game.revealed.items():
        hidden = [n for n in game.grid.neighbors(cell) if n not in game.revealed]
        mines = [n for n in hidden if board.is_mine(n)]
        if clue and len(mines) == clue and len(hidden) > clue:
            for mine in mines:
                if mine not in game.flags:
                    assert h.session.flag_cell(mine)
            return cell
    raise AssertionError("no number to chord")


def test_no_chording_starts_a_level_game_in_its_own_mode(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    assert session.chording and session.course is None
    assert session.start_drill(Rule.ZERO)
    first = session.game
    assert session.set_no_chord(True)
    assert session.game is not first
    assert session.no_chord and session.training is None
    assert session.stats.mode == NO_CHORD and session.stats.level is None
    assert not session.chording and session.course == "Beginner, no chording"
    # New Game and other levels keep it; drills are played with chords.
    assert session.new_game(Level.EXPERT)
    assert session.stats.mode == Mode.without_chords(Level.EXPERT)
    assert session.start_drill(Rule.ZERO)
    assert session.chording
    assert session.set_no_chord(False)
    assert session.stats.mode == Mode.of_level(Level.EXPERT)
    assert session.course is None


def test_chords_are_refused_and_the_game_is_recorded_apart(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    assert session.set_no_chord(True)
    h.first_click()
    cell = chordable(h)
    opened = len(session.game.revealed)
    session.confirm_risky = True
    assert not session.needs_confirmation(cell)
    assert not session.open_cell(cell)
    assert h.said[-1] == NO_CHORDING
    assert len(session.game.revealed) == opened
    assert not session.stats.assisted
    h.finish()
    session.update()
    (record,) = session.stats.history.records()
    assert record.mode == NO_CHORD and record.level is None
    assert record.outcome is Outcome.WON
    assert mode_label(record) == "Beginner, no chording"
    # It sets the mode's own best, outside the level statistics.
    assert session.stats.stats.level(Level.BEGINNER).played == 0
    assert session.stats.bests.get(NO_CHORD.key) is not None
    assert session.stats.records.rows()[0][0] == "Beginner, no chording"


def test_chording_still_works_in_level_games(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    cell = chordable(h)
    opened = len(h.session.game.revealed)
    assert h.session.open_cell(cell)
    assert len(h.session.game.revealed) > opened


def test_switching_is_refused_while_busy(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert h.session.open_cell(0)
    assert not h.session.set_no_chord(True)
    assert not h.session.no_chord


def test_beating_a_record_is_told(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    stats = h.session.stats
    h.win()
    h.session.update()
    assert stats.last_records == ()
    assert not any(s.startswith("New record") for s in h.said)

    def beaten(_record: object) -> None:
        stats.last_records = ("fewest clicks 3 (was 4)",)

    stats.listeners.append(beaten)
    h.session.new_game()
    h.win()
    h.session.update()
    assert h.said[-1] == "New record: fewest clicks 3 (was 4)."


def test_a_loaded_level_game_follows_the_option(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    path = tmp_path / "game.ms5.json"
    assert h.session.save(path)
    assert h.session.set_no_chord(True)
    assert h.session.load(path)
    h.executor.run()
    assert h.session.poll()
    assert h.session.stats.mode == NO_CHORD and h.session.stats.assisted
    assert h.session.level is Level.BEGINNER


def test_a_game_without_chording_resumes_without_chording(tmp_path: Path) -> None:
    old, path = autosaving(tmp_path)
    assert old.session.set_no_chord(True)
    old.first_click()
    old.clock.now += 5
    old.session.close()
    offer = read_autosave(path)
    assert offer is not None
    assert offer.mode == NO_CHORD and offer.no_chord
    assert offer.level is Level.BEGINNER
    assert offer.describe().startswith("An unfinished Beginner game without chording")
    h, _ = autosaving(tmp_path)
    assert h.session.saved_game() == offer
    assert h.session.resume_saved()
    h.executor.run()
    assert h.session.poll()
    assert h.said[-1] == RESUMED
    assert h.session.no_chord and not h.session.chording
    assert h.session.stats.mode == NO_CHORD and not h.session.stats.assisted
    h.finish()
    h.session.update()
    (record,) = h.session.stats.history.records()
    assert record.mode.kind is ModeKind.NOCHORD
    assert h.session.game.status is GameStatus.WON


def test_a_level_game_resumes_with_chording(tmp_path: Path) -> None:
    old, _ = autosaving(tmp_path)
    old.first_click()
    old.session.close()
    h, _ = autosaving(tmp_path)
    assert h.session.set_no_chord(True)
    assert h.session.saved_game() is not None
    assert h.session.resume_saved()
    h.executor.run()
    assert h.session.poll()
    assert not h.session.no_chord and h.session.chording
    assert h.session.stats.mode == Mode.of_level(Level.BEGINNER)
