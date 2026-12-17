"""Skill analysis: per-rule results, the tracker and the sitting summary."""

from __future__ import annotations

import lzma
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from board import Board, Grid
from game import (
    AssistKind,
    BoardRecord,
    Game,
    GameRecord,
    HistoryStore,
    Mode,
    ModeKind,
    Outcome,
    StatsRecorder,
)
from game.skills import (
    RuleResult,
    Sitting,
    SkillReport,
    SkillTracker,
    analyze_game,
    analyze_record,
    mode_label,
    proving_rule,
    report_of,
    totals,
    weakest_rule,
)
from generator import Level
from solver import KnowledgeState, ProbabilityEngine, Rule, Solver, Tier
from tests.fixtures import COIN, COIN_CLICK, ONE_TWO_ONE, ONE_TWO_ONE_CLICK
from tests.game.test_replay import play
from tests.game.test_stats import won_game

BEGINNER = Mode.of_level(Level.BEGINNER)
STRIP = Board(Grid(7, 1), frozenset({1, 5}))


def record_of(
    game: Game,
    *,
    outcome: Outcome = Outcome.WON,
    assists: tuple[AssistKind, ...] = (),
    mode: Mode = BEGINNER,
    seconds: float = 10.0,
    n: int = 0,
) -> GameRecord:
    board = game.board
    assert board is not None
    return GameRecord.new(
        mode=mode,
        level=Level(mode.name) if mode.kind is ModeKind.LEVEL else None,
        outcome=outcome,
        seconds=seconds,
        assists=assists,
        ended=1000.0 + n,
        board=BoardRecord(
            board.grid.width, board.grid.height, tuple(sorted(board.mines)), 0
        ),
        moves=game.moves,
    )


def report(**rules: tuple[int, int, float]) -> SkillReport:
    return SkillReport({Rule(name): RuleResult(*r) for name, r in rules.items()})


def test_rule_results_add_and_average() -> None:
    assert RuleResult().mean_seconds is None
    assert RuleResult().miss_rate is None
    total = RuleResult(2, 1, 3.0) + RuleResult(1, 1, 3.0)
    assert total == RuleResult(3, 2, 6.0)
    assert total.mean_seconds == 2.0
    assert total.miss_rate == pytest.approx(2 / 5)


def test_reports_add_per_rule_in_rule_order() -> None:
    a = SkillReport({Rule.SUBSET: RuleResult(1)}, guesses=2, blind=1, unknown=1)
    b = SkillReport({Rule.ZERO: RuleResult(2), Rule.SUBSET: RuleResult(0, 1)}, 1)
    total = a + b
    assert list(total.rules) == [Rule.ZERO, Rule.SUBSET]
    assert total.rules[Rule.SUBSET] == RuleResult(1, 1)
    assert (total.guesses, total.blind, total.unknown) == (3, 1, 1)


def test_report_round_trip() -> None:
    original = SkillReport({Rule.OVERLAP: RuleResult(2, 1, 4.5)}, 3, 1, 2)
    data = original.to_json()
    assert data["rules"] == {"Overlap": [2, 1, 4.5]}
    assert SkillReport.from_json(data) == original
    assert SkillReport.from_json({**data, "rules": {"Zero": [1, 0, 2]}}).rules == {
        Rule.ZERO: RuleResult(1, 0, 2.0)
    }


def _report_json(**changes: Any) -> dict[str, Any]:
    return {**SkillReport().to_json(), **changes}


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        _report_json(version=99),
        _report_json(extra=1),
        _report_json(rules=[]),
        _report_json(rules={"Zero": [1, 0]}),
        _report_json(rules={"Zero": "x"}),
        _report_json(rules={"Nope": [1, 0, 0.0]}),
        _report_json(rules={"Zero": [1, 0, "1"]}),
        _report_json(rules={"Zero": [1, 0, -1.0]}),
        _report_json(rules={"Zero": [1.0, 0, 1.0]}),
        _report_json(rules={"Zero": [True, 0, 1.0]}),
        _report_json(guesses=-1),
    ],
)
def test_malformed_reports_are_rejected(data: Any) -> None:
    with pytest.raises(ValueError):
        SkillReport.from_json(data)


def test_report_of_a_record() -> None:
    record = record_of(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1))
    assert report_of(record) is None
    assert report_of(replace(record, analysis={"version": 0})) is None
    stored = report(Zero=(1, 0, 1.0))
    assert report_of(replace(record, analysis=stored.to_json())) == stored


def test_totals_leave_out_assisted_and_unanalyzed_games() -> None:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    plain = replace(record_of(game), analysis=report(Zero=(2, 0, 2.0)).to_json())
    helped = replace(
        record_of(game, assists=(AssistKind.HINT_CELL,)),
        analysis=report(Zero=(5, 5, 5.0)).to_json(),
    )
    total = totals([plain, helped, plain, record_of(game)])
    assert total.rules == {Rule.ZERO: RuleResult(4, 0, 4.0)}


def test_the_weakest_rule_has_the_highest_miss_rate() -> None:
    assert weakest_rule(SkillReport()) is None
    assert weakest_rule(report(Zero=(5, 0, 0.0))) is None
    assert weakest_rule(report(Zero=(1, 1, 0.0), Subset=(3, 1, 0.0))) is Rule.ZERO
    # Equal rates: more misses wins, then the easier rule.
    assert weakest_rule(report(Zero=(1, 1, 0.0), Subset=(2, 2, 0.0))) is Rule.SUBSET
    assert weakest_rule(report(Overlap=(1, 1, 0.0), Subset=(1, 1, 0.0))) is (
        Rule.SUBSET
    )


def state_after(board: Board, *opened: int) -> KnowledgeState:
    return KnowledgeState(
        board.grid, board.mine_count, {c: board.clue(c) for c in opened}
    )


def test_a_cell_needs_the_hardest_tier_behind_its_proof() -> None:
    # Zero decides the middle cell, after Subset found both mines.
    state = state_after(ONE_TWO_ONE, 3, 4, 5, 6, 7, 8)
    assert proving_rule(state, [1], Solver()) is Rule.SUBSET
    # The mine count proves both ends once Full has found the mines.
    assert proving_rule(state_after(STRIP, 2, 3, 4), [0, 6], Solver()) is Rule.GLOBAL


def test_an_unprovable_cell_has_no_rule() -> None:
    assert proving_rule(state_after(COIN, COIN_CLICK), [1], Solver()) is None


def test_a_game_is_judged_rule_by_rule() -> None:
    forced = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    result = analyze_game(ONE_TWO_ONE, forced.moves)
    assert result == SkillReport({Rule.SUBSET: RuleResult(1, 0, 1.0)})

    missed = analyze_game(ONE_TWO_ONE, play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 0).moves)
    assert missed is not None
    assert missed.rules == {Rule.SUBSET: RuleResult(0, 1, 0.0)}
    assert (missed.guesses, missed.blind) == (1, 0)

    blind = analyze_game(COIN, play(COIN, COIN_CLICK, 0).moves)
    assert blind == SkillReport(guesses=1, blind=1)


def test_moves_too_large_to_judge_are_counted_apart() -> None:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 0)
    engine = ProbabilityEngine(region_cap=1)
    result = analyze_game(ONE_TWO_ONE, game.moves, engine=engine)
    assert result == SkillReport(unknown=1)


def test_flags_undos_and_auto_steps_are_not_judged() -> None:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK)
    game.toggle_flag(0, 1.5)
    game.toggle_flag(0, 1.6)
    game.auto_step(3.0)
    assert analyze_game(ONE_TWO_ONE, game.moves) == SkillReport()


def test_a_forced_move_the_solver_cannot_place_is_not_credited() -> None:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    # A solver capped below tier 1 never proves the middle cell.
    capped = Solver(max_tier=Tier.T0)
    assert analyze_game(ONE_TWO_ONE, game.moves, solver=capped) == SkillReport()


def test_a_canceled_analysis_gives_nothing() -> None:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    assert analyze_game(ONE_TWO_ONE, game.moves, canceled=lambda: True) is None


def test_records_are_judged_from_their_board() -> None:
    record = record_of(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1))
    assert analyze_record(record) == SkillReport({Rule.SUBSET: RuleResult(1, 0, 1.0)})
    assert analyze_record(record.pruned()) is None


def test_mode_labels() -> None:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    assert mode_label(record_of(game)) == "Beginner"
    drill = record_of(game, mode=Mode(ModeKind.DRILL, "Subset"))
    assert mode_label(drill) == "Subset drill"
    rung = record_of(game, mode=Mode(ModeKind.RUNG, "3"))
    assert mode_label(rung) == "Rung 3"
    custom = record_of(game, mode=Mode(ModeKind.CUSTOM, "Spiral"))
    assert mode_label(custom) == "Custom: Spiral"


def test_an_empty_sitting() -> None:
    assert Sitting().text() == "No games recorded yet in this sitting."
    assert Sitting().report() == SkillReport()


def test_the_sitting_summary() -> None:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    won = record_of(game, seconds=12.0)
    faster = record_of(game, seconds=8.25, n=1)
    lost = record_of(game, outcome=Outcome.LOST, seconds=30.0, n=2)
    helped = record_of(game, assists=(AssistKind.HINT_CELL,), seconds=5.0, n=3)
    drill = record_of(game, mode=Mode(ModeKind.DRILL, "Subset"), n=4)
    pending = record_of(game, outcome=Outcome.ABANDONED, seconds=4.0, n=5)
    pruned = record_of(game, n=6).pruned()
    sitting = Sitting([won, faster, lost, helped, drill, pending, pruned])
    sitting.reports = {
        won.id: SkillReport({Rule.ZERO: RuleResult(4, 0, 6.0)}, 2, 1),
        faster.id: report(Subset=(1, 2, 3.0)),
        lost.id: report(Overlap=(0, 1, 0.0)),
        helped.id: report(Region=(9, 9, 9.0)),
        drill.id: SkillReport(),
    }
    sitting.failed = {pruned.id}
    assert sitting.pending == 1
    assert sitting.text() == "\n".join(
        [
            "7 games in 1 min 19 s of play.",
            "Beginner: 4 won, 1 lost, 1 abandoned; best 8.2 s",
            "Subset drill: 1 won, 0 lost; best 10.0 s",
            "Assisted: 1 (left out of the skills below).",
            "Deductions:",
            "  Zero: 4 found, 1.5 s each",
            "  Subset: 1 found, 2 missed, 3.0 s each",
            "  Overlap: 0 found, 1 missed",
            "Guesses: 2, 1 with no provable alternative.",
            "Weakest rule: Overlap (1 of 1 missed).",
            "Still analyzing 1 game.",
        ]
    )


def test_a_short_sitting_without_deductions() -> None:
    game = play(COIN, COIN_CLICK, 0)
    lost = record_of(game, outcome=Outcome.LOST, seconds=3.0)
    sitting = Sitting([lost], {lost.id: SkillReport()})
    assert sitting.text() == "1 game in 3 s of play.\nBeginner: 0 won, 1 lost"


def test_a_sitting_with_only_blind_guesses() -> None:
    game = play(COIN, COIN_CLICK, 0)
    lost = record_of(game, outcome=Outcome.LOST, seconds=3.0)
    sitting = Sitting([lost], {lost.id: SkillReport(guesses=1, blind=1)})
    assert sitting.text().endswith(
        "Deductions:\nGuesses: 1, 1 with no provable alternative."
    )


# The history and the tracker.


def test_analysis_is_stored_in_the_active_file(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path)
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    first, second = record_of(game), record_of(game, n=1)
    store.append(first)
    store.append(second)
    stamp = store.stamp()
    assert store.set_analysis(first.id, {"a": 1})
    assert [r.analysis for r in store.records()] == [{"a": 1}, None]
    assert store.stamp() == stamp
    assert not store.set_analysis("missing", {"a": 1})


def test_analysis_is_stored_in_a_segment(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path, roll_size=2)
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    records = [record_of(game, n=n) for n in range(5)]
    for record in records:
        store.append(record)
    assert len(store.segments()) == 2
    before = store.segments()[1].read_bytes()
    assert store.set_analysis(records[0].id, {"b": 2})
    assert store.segments()[1].read_bytes() == before
    assert [r.analysis for r in store.records()] == [{"b": 2}, *[None] * 4]
    text = lzma.decompress(store.segments()[0].read_bytes()).decode()
    assert '"b": 2' in text


def test_the_recorder_tells_its_listeners(tmp_path: Path) -> None:
    recorder = StatsRecorder(tmp_path / "stats.json")
    heard: list[GameRecord] = []
    recorder.listeners.append(heard.append)
    recorder.start(won_game(5.0), Level.BEGINNER)
    recorder.update(5.0)
    assert [r.id for r in heard] == [r.id for r in recorder.history.records()]


def tracker(tmp_path: Path, **kwargs: Any) -> SkillTracker:
    return SkillTracker(HistoryStore(tmp_path), background=False, **kwargs)


def test_the_tracker_analyzes_submitted_games(tmp_path: Path) -> None:
    t = tracker(tmp_path)
    record = record_of(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1))
    t.store.append(record)
    t.submit(record)
    t.submit(record.pruned())  # kept in the sitting, never analyzed
    assert t.poll() == 0
    assert t.sitting.pending == 1
    t.drain()
    assert t.poll() == 1
    assert t.sitting.reports[record.id].rules == {Rule.SUBSET: RuleResult(1, 0, 1.0)}
    assert next(t.store.records()).analysis is not None
    assert len(t.sitting.records) == 2


def test_the_backlog_takes_the_newest_unanalyzed_records(tmp_path: Path) -> None:
    t = tracker(tmp_path, backlog=2)
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    records = [record_of(game, n=n) for n in range(4)]
    records[3] = replace(records[3], analysis={"done": True})
    for record in records:
        t.store.append(record)
    t.store.append(record_of(game, n=9).pruned())
    t.resume()
    t.drain()
    assert t.poll() == 2
    analyzed = [r.analysis is not None for r in t.store.records()]
    assert analyzed == [False, True, True, True, False]
    # Backlog games are not part of the sitting.
    assert t.sitting.reports == {}


def test_a_failed_analysis_is_reported_and_skipped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    t = tracker(tmp_path)
    record = record_of(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1))

    def broken(*_args: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("game.skills.analyze_record", broken)
    t.submit(record)
    t.drain()
    assert t.poll() == 1
    assert t.sitting.failed == {record.id}
    assert t.sitting.pending == 0
    assert "boom" in capsys.readouterr().err


def test_a_failed_write_keeps_the_result_in_the_sitting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    t = tracker(tmp_path)
    record = record_of(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1))

    def unwritable(*_args: object) -> bool:
        raise OSError("disk full")

    monkeypatch.setattr(t.store, "set_analysis", unwritable)
    t.submit(record)
    t.drain()
    assert t.poll() == 1
    assert record.id in t.sitting.reports
    assert "disk full" in capsys.readouterr().err


def test_a_closed_tracker_analyzes_nothing(tmp_path: Path) -> None:
    t = tracker(tmp_path)
    t.submit(record_of(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)))
    t.resume()
    t.close()
    t.drain()
    assert t.poll() == 0


def test_the_worker_thread_runs_jobs_and_stops(tmp_path: Path) -> None:
    t = SkillTracker(HistoryStore(tmp_path))
    record = record_of(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1))
    t.store.append(record)
    t.submit(record)
    deadline = time.monotonic() + 30
    while not t.poll() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert record.id in t.sitting.reports
    thread = t._thread
    assert isinstance(thread, threading.Thread)
    t.close()
    thread.join(timeout=30)
    assert not thread.is_alive()


def test_a_failed_backlog_analysis_is_left_for_next_time(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    t = tracker(tmp_path)
    t.store.append(record_of(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)))

    def broken(*_args: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("game.skills.analyze_record", broken)
    t.resume()
    t.drain()
    assert t.poll() == 1
    assert t.sitting.failed == set()
    assert next(t.store.records()).analysis is None
    assert "boom" in capsys.readouterr().err


def test_an_analysis_canceled_midway_gives_no_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    t = tracker(tmp_path)
    monkeypatch.setattr("game.skills.analyze_record", lambda *_args: None)
    t.submit(record_of(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)))
    t.drain()
    assert t.poll() == 0
    assert t.sitting.pending == 1


def test_a_sitting_without_guesses() -> None:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    won = record_of(game, seconds=2.0)
    sitting = Sitting([won], {won.id: report(Zero=(2, 0, 2.0))})
    assert sitting.text().endswith("Deductions:\n  Zero: 2 found, 1.0 s each")
