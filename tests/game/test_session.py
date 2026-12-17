from __future__ import annotations

import itertools
import json
from collections.abc import Callable
from concurrent.futures import Executor, Future
from dataclasses import replace
from pathlib import Path
from typing import Any, ParamSpec, TypeVar

import pytest

from analysis import cell_name
from game import (
    Game,
    GameStatus,
    Hint,
    Session,
    StatsRecorder,
    describe,
    dumps,
    status_line,
)
from game.assists import AssistKind
from game.history import Mode, Outcome
from game.practice import describe_region, describe_rule, open_targets, proven_safe
from game.session import (
    GENERATING,
    LADDER,
    LOADING,
    MISCLICK_NOTED,
    NO_BOARD_YET,
    NO_HINT,
    NO_RECOMMENDATION,
    ODDS_UNAVAILABLE,
    REPLAY_NO_MOVES,
    REPLAY_TOO_EARLY,
)
from game.skills import SkillTracker
from game.training import DRILLS, RUNGS
from generator import Generator, Level
from solver import ProbabilityEngine, ProbabilityStatus, Rule
from tests.game.test_training import analyzed

P = ParamSpec("P")
T = TypeVar("T")


class StepExecutor(Executor):
    """Hold submitted work until ``run`` is called, like a busy thread."""

    def __init__(self) -> None:
        self.queue: list[tuple[Future[Any], Callable[[], Any]]] = []
        self.shut_down = False

    def submit(
        self, fn: Callable[P, T], /, *args: P.args, **kwargs: P.kwargs
    ) -> Future[T]:
        future: Future[T] = Future()
        self.queue.append((future, lambda: fn(*args, **kwargs)))
        return future

    def run(self) -> None:
        queue, self.queue = self.queue, []
        for future, work in queue:
            if future.cancelled():
                continue
            try:
                future.set_result(work())
            except Exception as error:
                future.set_exception(error)

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        self.shut_down = True


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class Harness:
    def __init__(
        self,
        tmp_path: Path,
        level: Level = Level.BEGINNER,
        engine: ProbabilityEngine | None = None,
        autosave: Path | None = None,
    ) -> None:
        self.executor = StepExecutor()
        self.clock = Clock()
        self.said: list[str] = []
        self.generator = Generator()
        recorder = StatsRecorder(tmp_path / "stats.json")
        self.skills = SkillTracker(recorder.history, background=False)
        self.session = Session(
            self.generator,
            recorder,
            skills=self.skills,
            say=self.said.append,
            executor=self.executor,
            clock=self.clock,
            seeds=itertools.count(1).__next__,
            level=level,
            engine=engine,
            autosave=autosave,
        )

    def first_click(self) -> None:
        grid = self.session.game.grid
        assert self.session.open_cell(grid.cell(grid.width // 2, grid.height // 2))
        assert self.session.busy
        self.executor.run()
        assert self.session.poll()

    def win(self) -> None:
        self.first_click()
        self.finish()

    def finish(self) -> None:
        game = self.session.game
        while game.status is GameStatus.PLAYING:
            self.clock.now += 1.0
            game.auto_step(self.clock.now)


def test_a_session_starts_a_game_at_its_level(tmp_path: Path) -> None:
    h = Harness(tmp_path, Level.ADVANCED)
    session = h.session
    assert session.level is Level.ADVANCED
    assert session.seed == 1
    assert session.game.status is GameStatus.READY
    assert not session.busy
    assert not session.poll()  # nothing pending
    assert session.status_text() == status_line(session.game, h.clock.now)


def test_new_games_keep_or_change_the_level(tmp_path: Path) -> None:
    session = Harness(tmp_path).session
    first = session.game
    assert session.new_game()
    assert session.game is not first
    assert session.level is Level.BEGINNER
    assert session.seed == 2
    assert session.new_game(Level.EXPERT)
    assert session.level is Level.EXPERT
    assert session.game.grid.width == 30


def test_the_first_click_generates_in_the_background(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    game = session.game
    assert session.open_cell(0)
    assert session.busy
    assert session.status_text() == GENERATING
    assert not session.poll()  # still running
    # While busy, every action is ignored.
    assert not session.open_cell(1)
    assert not session.flag_cell(1)
    assert not session.new_game()
    assert not session.save(tmp_path / "x.ms5.json")
    assert not session.load(tmp_path / "x.ms5.json")
    assert session.game is game
    h.executor.run()
    assert session.poll()
    assert not session.busy
    assert game.status is GameStatus.PLAYING
    assert 0 in game.revealed


def test_generation_errors_surface_when_polled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = Harness(tmp_path)

    def fail(_cell: int, _now: float) -> frozenset[int]:
        raise RuntimeError("no board")

    monkeypatch.setattr(h.session.game, "reveal", fail)
    h.session.open_cell(0)
    h.executor.run()
    with pytest.raises(RuntimeError, match="no board"):
        h.session.poll()
    assert not h.session.busy


def test_moves_after_the_first_click(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    session = h.session
    game = session.game
    board = game.board
    assert board is not None
    hidden = [c for c in game.grid.cells() if c not in game.revealed]
    safe = next(c for c in hidden if not board.is_mine(c))
    assert session.flag_cell(safe)
    assert safe in game.flags
    assert session.flag_cell(safe)
    assert session.open_cell(safe)
    assert safe in game.revealed
    # Opening an opened number chords it.
    opened = len(game.revealed)
    assert session.open_cell(safe)
    assert len(game.revealed) >= opened
    assert not session.busy


def test_a_win_records_a_best_time_notice(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.win()
    session = h.session
    assert session.game.status is GameStatus.WON
    session.update()
    assert session.notice.startswith("  New best time! ")
    assert session.status_text().endswith(session.notice)
    session.update()  # recorded once; the notice stays
    assert session.notice
    assert session.new_game()
    assert session.notice == ""


def test_recorded_games_are_analyzed_into_the_sitting(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.win()
    h.session.update()
    sitting = h.skills.sitting
    assert len(sitting.records) == 1 and sitting.pending == 1
    h.skills.drain()
    assert h.skills.poll() == 1
    record = sitting.records[0]
    assert record.id in sitting.reports and sitting.pending == 0
    (stored,) = h.session.stats.history.records()
    assert stored.analysis == sitting.reports[record.id].to_json()


def test_close_stops_the_skill_tracker(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.session.close()
    assert h.skills._stop.is_set()


def test_a_loss_records_no_notice(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    game = h.session.game
    board = game.board
    assert board is not None
    mine = next(c for c in game.grid.cells() if board.is_mine(c))
    h.clock.now += 1.0  # not so soon that it looks like a misclick
    h.session.open_cell(mine)
    assert h.session.misclick is None
    h.session.update()
    assert game.status is GameStatus.LOST
    assert h.session.notice == ""
    assert h.session.stats.stats.level(Level.BEGINNER).lost == 1


def test_saving(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    assert not session.save(None)
    assert h.said == ["Nothing to save before the first click"]
    h.first_click()
    assert not session.save(None)  # only checks; nothing written
    assert not session.save(tmp_path)  # a folder cannot be written
    assert h.said[-1].startswith("Could not save: ")
    target = tmp_path / "game.ms5.json"
    assert session.save(target)
    assert h.said[-1] == "Saved to game.ms5.json."
    assert json.loads(target.read_text(encoding="utf-8"))["version"]


def test_loading_a_save(tmp_path: Path) -> None:
    source = Harness(tmp_path / "a", Level.INTERMEDIATE)
    source.first_click()
    source.clock.now += 7.0
    path = tmp_path / "game.ms5.json"
    path.write_text(dumps(source.session.game, source.clock.now), encoding="utf-8")

    h = Harness(tmp_path)
    session = h.session
    assert session.level is Level.BEGINNER
    assert session.load(path)
    assert session.busy
    assert session.status_text() == LOADING
    h.clock.now += 30.0  # loading time does not count as play
    h.executor.run()
    assert session.poll()
    loaded = session.game
    assert loaded.generated is not None
    assert loaded.revealed == source.session.game.revealed
    assert loaded.elapsed(h.clock.now) == pytest.approx(7.0)
    assert session.level is Level.INTERMEDIATE
    assert session.stats.assisted
    assert h.said[-1] == "Game loaded."


def test_loading_problems_are_reported(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    assert not session.load(tmp_path / "missing.ms5.json")
    assert h.said[-1].startswith("Could not open: ")
    bad = tmp_path / "bad.ms5.json"
    bad.write_text("{}", encoding="utf-8")
    game = session.game
    assert session.load(bad)
    h.executor.run()
    assert session.poll()
    assert session.game is game
    assert h.said[-1].startswith("Malformed save")


def test_close_stops_work_and_the_generator(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.session.close()
    assert h.executor.shut_down


def test_a_default_session_uses_a_thread(tmp_path: Path) -> None:
    session = Session(Generator(), StatsRecorder(tmp_path / "stats.json"))
    assert session.open_cell(0)
    session._pending.result(timeout=60)  # type: ignore[union-attr]
    assert session.poll()
    assert session.game.status is GameStatus.PLAYING
    session.close()


def test_assists_before_the_first_click_mark_nothing(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    session.overlay = True
    hint = session.hint()
    assert hint is not None and hint.explanation is None
    assert h.said == [NO_HINT]
    assert session.auto_step() is None
    assert session.probabilities() is None
    assert session.proof() is None
    assert h.said[-1] == NO_BOARD_YET
    assert not session.stats.assisted


def test_assists_are_ignored_while_busy(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    session.overlay = True
    assert session.open_cell(0)
    assert session.hint() is None
    assert session.auto_step() is None
    assert session.probabilities() is None
    assert session.proof() is None
    assert h.said == []
    assert not session.stats.assisted


def test_which_assists_would_first_mark_the_game(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    # Before the first click only an assist that keeps working counts.
    assert not session.would_mark_assisted()
    assert session.would_mark_assisted(before_start=True)
    assert session.open_cell(0)
    assert not session.would_mark_assisted(before_start=True)
    h.executor.run()
    assert session.poll()
    assert session.would_mark_assisted()
    session.hint()
    assert not session.would_mark_assisted(before_start=True)


def test_a_finished_game_would_not_be_marked(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.win()
    assert not h.session.would_mark_assisted(before_start=True)


def test_a_hint_marks_the_game_and_explains_itself(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    session = h.session
    session.hint()
    session.hint()
    hint = session.hint()
    assert hint is not None and hint.explanation is not None
    assert h.said[-1] == describe(hint.explanation)
    assert session.stats.assisted


def test_a_hint_warns_about_a_wrong_flag_it_relies_on(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    session = h.session
    while True:  # find a step that proves cells safe
        hint = session.hint()
        assert hint is not None and hint.step is not None
        if hint.step.safe:
            break
        session.auto_step()
    wrong = min(hint.step.safe)
    assert session.flag_cell(wrong)
    session.hint()
    session.hint()
    hint = session.hint()
    assert hint is not None and wrong in hint.wrong_flags
    assert h.said[-1].endswith(" is wrong.")
    assert "\nCareful: the flag on " in h.said[-1]


def test_hints_without_a_deduction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = Harness(tmp_path)
    h.first_click()
    game = h.session.game
    monkeypatch.setattr(game, "hint", lambda: Hint(None, None, frozenset()))
    assert h.session.hint() is not None
    assert h.said[-1] == NO_HINT
    # An auto step with nothing to play says nothing.
    played = h.session.auto_step()
    assert played is not None and played.explanation is None
    assert h.said[-1] == NO_HINT
    monkeypatch.undo()
    h.finish()
    # After the end the panel is cleared rather than told "no hint".
    assert h.session.hint() is not None
    assert h.said[-1] == ""


def test_auto_steps_play_and_explain_until_the_game_ends(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    session = h.session
    while session.game.status is GameStatus.PLAYING:
        played = session.auto_step()
        assert played is not None and played.explanation is not None
        assert h.said[-1] == describe(played.explanation)
    assert session.game.status is GameStatus.WON
    assert session.auto_step() is None
    assert session.stats.assisted


def test_the_probability_overlay(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    session = h.session
    assert session.probabilities() is None  # the overlay is off
    assert not session.stats.assisted
    session.overlay = True
    odds = session.probabilities()
    assert odds is not None and odds.status is ProbabilityStatus.EXACT
    assert session.stats.assisted
    assert session.probabilities() is odds  # cached until cells open
    assert ODDS_UNAVAILABLE not in session.status_text()
    opened = len(session.game.revealed)
    while len(session.game.revealed) == opened:
        session.auto_step()
    assert session.probabilities() is not odds


def test_the_status_line_notes_approximate_probabilities(tmp_path: Path) -> None:
    h = Harness(tmp_path, engine=ProbabilityEngine(region_cap=1))
    h.first_click()
    session = h.session
    session.overlay = True
    odds = session.probabilities()
    assert odds is not None and odds.status is not ProbabilityStatus.EXACT
    assert ODDS_UNAVAILABLE in session.status_text()


def test_showing_the_proof_marks_the_game(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    generated = h.session.game.generated
    assert generated is not None
    assert h.session.proof() is generated.proof
    assert h.session.stats.assisted


def test_replay_waits_for_the_end_of_the_game(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    h.first_click()
    assert not session.replay_ready
    assert session.replay() is None
    assert h.said[-1] == REPLAY_TOO_EARLY
    h.finish()
    assert session.replay_ready
    assert session.replay() is session.game
    assert not session.stats.assisted  # replay is not an assist


def test_replay_needs_recorded_moves(tmp_path: Path) -> None:
    source = Harness(tmp_path / "a")
    source.first_click()
    data = json.loads(dumps(source.session.game, source.clock.now))
    del data["moves"]
    path = tmp_path / "old.ms5.json"
    path.write_text(json.dumps(data), encoding="utf-8")

    h = Harness(tmp_path)
    session = h.session
    assert session.load(path)
    h.executor.run()
    assert session.poll()
    while session.game.status is GameStatus.PLAYING:
        session.auto_step()
    assert session.game.finished
    assert not session.replay_ready
    assert session.replay() is None
    assert h.said[-1] == REPLAY_NO_MOVES


def test_status_line() -> None:
    game = Game.for_level(Level.BEGINNER)
    assert status_line(game, 0.0) == "Mines  10   Time    0   Click anywhere to start"


# The hint ladder and the safety check.


def _position_with_hint(h: Harness) -> None:
    h.first_click()
    assert h.session.game.hint().explanation is not None


def test_hints_escalate_from_region_to_rule_to_cell(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    _position_with_hint(h)
    game = session.game
    item = game.hint().explanation
    assert item is not None

    session.hint()
    assert session.stats.assists == {AssistKind.HINT_REGION}
    assert h.said[-1] == describe_region(item, game.grid)
    shown = session.hint_highlight
    assert shown is not None and not shown.safe and not shown.mines
    assert shown.sources == item.sources

    session.hint()
    assert session.stats.assists == {AssistKind.HINT_REGION, AssistKind.HINT_RULE}
    assert h.said[-1] == describe_rule(item, game.grid)
    assert item.rule.value in h.said[-1]
    assert not any(
        cell_name(game.grid, c) in h.said[-1]
        for c in item.safe | item.mines
        if c not in item.sources
    )

    session.hint()
    assert AssistKind.HINT_CELL in session.stats.assists
    assert h.said[-1].startswith(describe(item))
    assert session.hint_highlight == item
    session.hint()  # the last level stays
    assert session.hint_highlight == item


def test_a_move_or_undo_restarts_the_ladder(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    _position_with_hint(h)
    game = session.game
    session.hint()
    session.hint()
    hidden = next(c for c in game.grid.cells() if c not in game.revealed)
    session.flag_cell(hidden)
    session.hint()
    assert session.hint_highlight is not None
    assert not session.hint_highlight.safe and not session.hint_highlight.mines
    assert "Look at" in h.said[-1]

    # A loss, then undo, starts over too.
    session.hint()
    session.hint()
    mine = min(game.generated.board.mines - game.flags)  # type: ignore[union-attr]
    session.open_cell(mine)
    assert session.undo()
    session.hint()
    assert "Look at" in h.said[-1]


def test_a_new_game_restarts_the_ladder(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    _position_with_hint(h)
    session.hint()
    session.hint()
    session.new_game()
    h.first_click()
    session.hint()
    assert "Look at" in h.said[-1]


def test_hints_mark_nothing_outside_play(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    session.hint()
    assert session.stats.assists == set()
    assert session.hint_highlight is None


def test_describe_region_names_a_single_clue(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    _position_with_hint(h)
    game = h.session.game
    item = game.hint().explanation
    assert item is not None
    one = replace(item, sources=frozenset(list(item.sources)[:1]))
    assert "1 clue (" in describe_region(one, game.grid)
    none = replace(item, sources=frozenset())
    assert "mine count" in describe_rule(none, game.grid)


def test_the_safety_check_is_off_by_default(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    game = h.session.game
    mine = min(game.generated.board.mines)  # type: ignore[union-attr]
    assert not h.session.needs_confirmation(mine)
    assert AssistKind.SAFETY_CHECK not in h.session.stats.assists


def test_the_safety_check_asks_about_unproven_opens(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    session.confirm_risky = True
    # Nothing to check before the first click.
    assert not session.needs_confirmation(0)
    h.first_click()
    game = session.game
    assert AssistKind.SAFETY_CHECK not in session.stats.assists
    safe = min(proven_safe(game))
    assert not session.needs_confirmation(safe)
    assert AssistKind.SAFETY_CHECK not in session.stats.assists
    mine = min(game.generated.board.mines)  # type: ignore[union-attr]
    assert session.needs_confirmation(mine)
    assert AssistKind.SAFETY_CHECK in session.stats.assists
    # The answer is the UI's: nothing was opened.
    assert mine not in game.revealed
    assert session.needs_confirmation(mine)  # cached analysis, still asks
    # Flagged and opened-without-effect clicks need nothing.
    session.flag_cell(mine)
    assert not session.needs_confirmation(mine)


def test_the_safety_check_covers_chords(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    session.confirm_risky = True
    h.first_click()
    game = session.game
    number = next(c for c, clue in game.revealed.items() if clue > 0)
    # Not enough flags: the chord does nothing, so nothing to confirm.
    assert not session.needs_confirmation(number)
    # Flag the wrong cells around it: the chord would open the real mines.
    mines = game.generated.board.mines  # type: ignore[union-attr]
    neighbors = game.grid.neighbors(number)
    wrong = [n for n in neighbors if n not in mines and n not in game.revealed]
    for cell in wrong[: game.revealed[number]]:
        session.flag_cell(cell)
    if len(game.flags) == game.revealed[number]:
        assert session.needs_confirmation(number) == bool(
            open_targets(game, number) - proven_safe(game)
        )
    # A number with every neighbor open has no chord targets.
    assert open_targets(game, next(iter(game.revealed))) is not None


def test_busy_sessions_skip_the_safety_check(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.session.confirm_risky = True
    h.session.open_cell(0)
    assert h.session.busy
    assert not h.session.needs_confirmation(1)
    h.executor.run()
    h.session.poll()


def test_unproven_opens_are_empty_outside_play_and_on_flags(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    game = h.session.game
    assert open_targets(game, 0) == frozenset()
    h.first_click()
    hidden = next(c for c in game.grid.cells() if c not in game.revealed)
    game.toggle_flag(hidden, 0.0)
    assert open_targets(game, hidden) == frozenset()


def test_a_win_notice_gives_splits_then_the_gap_to_the_best(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.win()
    h.session.update()
    first = h.session.notice
    assert first.startswith("  New best time! ")
    assert "25% " in first and "75% " in first

    # A second, slower game: shown against the best.
    assert h.session.new_game()
    h.first_click()
    h.clock.now += 50.0
    h.finish()
    h.session.update()
    assert " s on your best; min " in h.session.notice
    assert h.session.notice.endswith("%")
    assert "New best" not in h.session.notice


def test_assisted_wins_get_no_best_notice(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    assert h.session.hint() is not None
    h.finish()
    h.session.update()
    assert h.session.notice == ""


def test_the_ghost_races_the_best_run_of_the_level(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    assert h.session.ghost() is None  # no best yet
    h.finish()
    h.session.update()
    assert h.session.ghost() is None  # not in progress

    assert h.session.new_game()
    assert h.session.ghost() is None  # before the first click
    h.first_click()
    ghost = h.session.ghost()
    assert ghost is not None
    assert 0 < ghost.mine <= 1 and "You" in ghost.text
    assert not h.session.stats.assisted  # watching the ghost is no assist

    # A custom board has no best.
    game = h.session.game
    h.session.stats.start(game, None)
    assert h.session.ghost() is None
    assert h.session.stats.level is None


# Training: drills, the ladder and the recommended drill.


def test_a_drill_plays_its_boards_until_a_level_is_chosen(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    drill = DRILLS[Rule.SUBSET]
    assert h.session.course is None
    assert h.session.start_drill(Rule.SUBSET)
    assert h.session.training is drill and h.session.course == "Subset drill"
    assert h.session.stats.mode == drill.mode and h.session.stats.level is None
    assert h.said[-1].startswith("Subset drill: 9 by 9 boards with 14 mines")
    assert "at least 6 times" in h.said[-1]
    h.win()
    h.session.update()
    assert h.session.notice.startswith("  New best time! ")
    (record,) = h.session.stats.history.records()
    assert record.mode == drill.mode
    assert h.session.stats.stats.levels == {}

    # New Game deals another drill board, without a new intro.
    said = len(h.said)
    assert h.session.new_game()
    assert h.session.stats.mode == drill.mode and len(h.said) == said
    # A level leaves the drill.
    assert h.session.new_game(Level.EXPERT)
    assert h.session.training is None and h.session.course is None
    assert h.session.stats.mode == Mode.of_level(Level.EXPERT)


def test_a_one_step_drill_says_once(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert h.session.start_drill(Rule.GLOBAL)
    assert "Global at least once." in h.said[-1]


def test_the_ladder_moves_with_each_rung_game(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert h.session.start_ladder()
    assert h.session.training == LADDER
    assert h.session.course == "Rung 1 of 9 (Beginner)"
    assert h.said[-1].startswith("Rung 1 of 9 (Beginner)\nThe ladder: ")
    h.win()
    h.session.update()
    assert h.said[-1] == "Up to Rung 2 of 9."
    # The finished game is still the one shown until New Game.
    assert h.session.course == "Rung 1 of 9 (Beginner)"
    assert h.session.new_game()
    assert h.session.stats.mode == RUNGS[1].mode
    assert h.said[-1] == "Rung 2 of 9"

    # Abandoning a started rung counts as a loss, said before the next rung.
    h.first_click()
    assert h.session.new_game()
    assert h.said[-1].startswith("One more loss in a row moves you down a rung.\n")
    h.first_click()
    assert h.session.start_ladder()
    assert h.said[-1].startswith("Down to Rung 1 of 9 (Beginner).\nRung 1 of 9")
    assert h.session.stats.mode == RUNGS[0].mode


def test_leaving_a_rung_for_a_level_still_moves_the_ladder(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert h.session.start_ladder()
    h.first_click()
    assert h.session.new_game(Level.BEGINNER)
    assert h.said[-1] == "One more loss in a row moves you down a rung."
    assert h.session.stats.ladder.state.losses == 1


def test_the_recommended_drill(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert not h.session.start_recommended()
    assert h.said[-1] == NO_RECOMMENDATION
    assert h.session.training is None

    h.session.stats.history.append(analyzed(1, Subset=(4, 1), Overlap=(1, 1)))
    assert h.session.start_recommended()
    assert h.session.training is DRILLS[Rule.OVERLAP]
    assert h.said[-1].startswith(
        "Recommended for you: the rule you miss most is Overlap.\nOverlap drill: "
    )


def test_training_waits_while_busy(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    grid = h.session.game.grid
    assert h.session.open_cell(grid.cell(0, 0))
    assert not h.session.start_drill(Rule.ZERO)
    assert not h.session.start_ladder()
    assert not h.session.start_recommended()
    assert not h.session.new_game(Level.EXPERT)
    assert h.session.training is None and h.session.level is Level.BEGINNER


def test_loading_a_save_leaves_training(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    path = tmp_path / "game.ms5.json"
    assert h.session.save(path)
    assert h.session.start_drill(Rule.ZERO)
    assert h.session.load(path)
    h.executor.run()
    assert h.session.poll()
    assert h.session.training is None


def test_the_ghost_races_the_best_of_a_drill(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert h.session.start_drill(Rule.ZERO)
    h.win()
    h.session.update()
    assert h.session.new_game()
    h.first_click()
    assert h.session.ghost() is not None


def test_why_not_needs_a_board_and_marks_a_game_in_progress(tmp_path: Path) -> None:
    from game.session import ASK_WHY_NOT
    from game.whynot import Verdict

    h = Harness(tmp_path)
    session = h.session
    assert not session.ask_why_not()
    assert h.said[-1] == NO_BOARD_YET
    assert session.why_not(0) is None
    session.open_cell(0)
    assert not session.ask_why_not()  # busy generating
    assert session.why_not(0) is None
    h.executor.run()
    session.poll()
    assert session.ask_why_not()
    assert session.asking and h.said[-1] == ASK_WHY_NOT
    answer = session.why_not(0)
    assert answer is not None and answer[0].verdict is Verdict.OPEN
    assert not session.asking
    assert AssistKind.WHY_NOT in session.stats.assists
    h.finish()
    session.new_game()
    h.first_click()
    h.finish()
    assert session.why_not(0) is not None
    assert not session.stats.assists  # asked after the game ended


def test_marks_and_cycles_go_to_the_game(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    session = h.session
    game = session.game
    hidden = next(c for c in game.grid.cells() if c not in game.revealed)
    assert session.mark_cell(hidden)
    assert game.marks == {hidden}
    assert session.cycle_cell(hidden)  # a mark steps back to hidden
    assert not game.marks and not game.flags
    assert session.cycle_cell(hidden)
    assert game.flags == {hidden}
    assert not session.stats.assisted  # marks are no assist


def test_marks_and_cycles_are_ignored_while_busy(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert h.session.open_cell(0)
    assert not h.session.mark_cell(1)
    assert not h.session.cycle_cell(1)
    h.executor.run()
    h.session.poll()


def test_the_flag_check_marks_the_game_and_finds_wrong_flags(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    session.flag_check = True
    assert session.flag_warnings() is None  # before the first click
    assert not session.stats.assisted
    h.first_click()
    game = session.game
    safe = min(proven_safe(game))
    session.flag_cell(safe)
    found = session.flag_warnings()
    assert found is not None and safe in found.wrong_flags
    assert AssistKind.FLAG_CHECK in session.stats.assists
    session.flag_cell(safe)
    clean = session.flag_warnings()
    assert clean is not None and clean.empty


def test_the_flag_check_is_off_by_default_and_skips_busy_and_finished(
    tmp_path: Path,
) -> None:
    h = Harness(tmp_path)
    h.first_click()
    session = h.session
    assert session.flag_warnings() is None
    assert AssistKind.FLAG_CHECK not in session.stats.assists
    session.flag_check = True
    h.finish()
    assert session.flag_warnings() is None  # the game is over
    h2 = Harness(tmp_path / "busy")
    h2.session.flag_check = True
    h2.session.open_cell(0)
    assert h2.session.flag_warnings() is None
    h2.executor.run()
    h2.session.poll()


def _edge_mine(h: Harness) -> tuple[int, tuple[float, float]]:
    # A mine next to a hidden cell the view proves safe, and a point
    # near the mine's edge toward that cell.
    game = h.session.game
    board = game.board
    assert board is not None
    safe = proven_safe(game) - game.revealed.keys()
    grid = game.grid
    for cell in sorted(safe):
        for mine in grid.neighbors(cell):
            if board.is_mine(mine) and mine not in game.flags:
                (sx, sy), (mx, my) = grid.coords(cell), grid.coords(mine)
                return mine, (0.5 + 0.45 * (sx - mx), 0.5 + 0.45 * (sy - my))
    raise AssertionError("no mine beside a proven-safe cell")


def test_a_click_at_the_edge_of_a_safe_cell_asks_about_a_misclick(
    tmp_path: Path,
) -> None:
    h = Harness(tmp_path)
    h.first_click()
    session = h.session
    mine, where = _edge_mine(h)
    h.clock.now += 5.0
    assert session.open_cell(mine, where)
    misclick = session.misclick
    assert misclick is not None and misclick.safe and misclick.gap is None
    assert "edge of" in misclick.question()
    session.update()
    assert not session.stats.recorded
    session.answer_misclick(True)
    assert session.misclick is None
    record = session.stats.last_record
    assert record is not None and record.misclick
    assert h.said[-1] == MISCLICK_NOTED
    assert session.stats.stats.level(Level.BEGINNER).lost == 1
    session.answer_misclick(True)  # nothing is waiting: no change
    assert session.stats.stats.level(Level.BEGINNER).lost == 1


def test_a_click_near_the_center_is_no_misclick(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    mine, _ = _edge_mine(h)
    h.clock.now += 5.0
    assert h.session.open_cell(mine, (0.5, 0.5))
    assert h.session.misclick is None


def test_a_fast_losing_click_asks_and_no_keeps_a_plain_loss(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    session = h.session
    mine, _ = _edge_mine(h)
    h.clock.now += 0.05
    assert session.open_cell(mine)
    misclick = session.misclick
    assert misclick is not None and not misclick.safe and misclick.gap is not None
    session.answer_misclick(False)
    record = session.stats.last_record
    assert record is not None and not record.misclick


def test_a_losing_chord_can_look_like_a_misclick(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    session = h.session
    game = session.game
    board = game.board
    assert board is not None
    # Flag a safe neighbor of a number beside a mine, then chord it.
    number = next(
        c
        for c in sorted(game.revealed)
        if game.revealed[c] == 1
        and any(
            n not in game.revealed and not board.is_mine(n)
            for n in game.grid.neighbors(c)
        )
    )
    wrong = next(
        n
        for n in game.grid.neighbors(number)
        if n not in game.revealed and not board.is_mine(n)
    )
    session.flag_cell(wrong)
    assert session.open_cell(number)
    assert game.status is GameStatus.LOST
    assert session.misclick is not None and not session.misclick.safe


@pytest.mark.parametrize("leave", ["new_game", "undo", "close"])
def test_leaving_a_pending_misclick_records_a_plain_loss(
    tmp_path: Path, leave: str
) -> None:
    h = Harness(tmp_path)
    h.first_click()
    session = h.session
    mine, _ = _edge_mine(h)
    assert session.open_cell(mine)
    assert session.misclick is not None
    record_count = len(list(session.stats.history.records()))
    getattr(session, leave)()
    assert session.misclick is None
    records = list(session.stats.history.records())
    assert len(records) == record_count + 1
    assert records[-1].outcome is Outcome.LOST and not records[-1].misclick
