"""History records, their summaries and the stores that keep them."""

from __future__ import annotations

import json
import lzma
from collections.abc import Iterator
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

import pytest

from game import (
    AssistKind,
    BoardRecord,
    GameRecord,
    HistoryStore,
    Mode,
    ModeKind,
    Move,
    MoveKind,
    Outcome,
    Stats,
    StatsRecorder,
    Summary,
)
from game.history import (
    HISTORY_VERSION,
    best_holders,
    describe_efficiency,
    history_dir,
    mean_efficiencies,
    summarize,
)
from game.stats import load
from generator import Level
from tests.game.test_stats import new_game, won_game

BEGINNER = Mode.of_level(Level.BEGINNER)
BOARD = BoardRecord(3, 3, (0, 2), 7)
MOVES = (
    Move(MoveKind.REVEAL, 7, (7,), (3, 4, 5, 6, 7, 8), None, 0.0),
    Move(MoveKind.FLAG, 0, (0,), (), None, 2.0),
    Move(MoveKind.FLAG, 1, (1,), (), None, 3.0),
    Move(MoveKind.UNFLAG, 1, (1,), (), None, 4.0),
    Move(MoveKind.CHORD, 4, (1,), (1,), None, 10.0),
)


def make(
    n: int = 0,
    *,
    seconds: float = 10.0,
    outcome: Outcome = Outcome.WON,
    mode: Mode = BEGINNER,
    assists: tuple[AssistKind, ...] = (),
    full: bool = True,
) -> GameRecord:
    level = Level(mode.name) if mode.kind is ModeKind.LEVEL else None
    return GameRecord.new(
        mode=mode,
        level=level,
        outcome=outcome,
        seconds=seconds,
        assists=assists,
        ended=1000.0 + n,
        board=BOARD if full else None,
        moves=MOVES if full else None,
    )


def test_summary_metrics() -> None:
    summary = summarize(MOVES, BOARD.mines, Outcome.WON)
    assert summary.moves == 5
    assert summary.clicks == 2
    assert summary.opened == 7
    assert summary.clicks_per_cell == pytest.approx(2 / 7)
    assert summary.wasted_clicks == 2  # the flag on 1 and its removal
    assert summary.first_move_seconds == 2.0
    assert summary.longest_pause == 6.0
    assert summary.mean_gap == pytest.approx(10 / 4)
    assert (summary.flags_placed, summary.flags_final) == (2, 1)
    assert (summary.flags_correct, summary.flag_precision) == (1, 1.0)
    assert (summary.undos, summary.lost) == (0, False)


def test_summary_of_thin_games() -> None:
    assert summarize((), (), Outcome.LOST) == Summary(lost=True)
    flag_only = (Move(MoveKind.FLAG, 1, (1,), (), None, 0.0),)
    thin = summarize(flag_only, (0,), Outcome.ABANDONED)
    assert thin.first_move_seconds is None and thin.flag_precision == 0.0
    one = (Move(MoveKind.REVEAL, 0, (0,), (0,), None, 0.0),)
    assert summarize(one, (), Outcome.ABANDONED).first_move_seconds is None
    empty_click = (Move(MoveKind.REVEAL, 0, (0,), (), None, 0.0),)
    assert summarize(empty_click, (), Outcome.ABANDONED).wasted_clicks == 1
    assert summarize(empty_click, (), Outcome.ABANDONED).clicks_per_cell is None


def test_summary_counts_undos() -> None:
    moves = (
        Move(MoveKind.REVEAL, 0, (0,), (0,), None, 0.0),
        Move(MoveKind.REVEAL, 1, (1,), (), 1, 1.0),
        Move(MoveKind.UNDO, 1, (1,), (), None, 1.0),
    )
    summary = summarize(moves, (1,), Outcome.LOST)
    assert (summary.undos, summary.lost, summary.wasted_clicks) == (1, True, 0)


def test_record_round_trip_full_and_pruned() -> None:
    record = make(assists=(AssistKind.UNDO, AssistKind.HINT_CELL))
    assert record.assists == (AssistKind.HINT_CELL, AssistKind.UNDO)
    assert record.assisted and record.full
    assert record.started == record.ended - record.seconds
    assert GameRecord.from_json(json.loads(json.dumps(record.to_json()))) == record
    pruned = record.pruned()
    assert not pruned.full and pruned.summary == record.summary
    again = GameRecord.from_json(json.loads(json.dumps(pruned.to_json())))
    assert again == pruned
    assert make(full=False).summary == Summary()


def test_a_misclick_is_kept_on_a_loss_and_drops_the_losing_move() -> None:
    plain = make(outcome=Outcome.LOST)
    assert not plain.misclick and "misclick" not in plain.to_json()
    assert plain.judged_moves == MOVES
    record = replace(plain, misclick=True)
    assert GameRecord.from_json(record.to_json()) == record
    assert record.judged_moves == MOVES[:-1]
    assert record.pruned().judged_moves is None
    won = GameRecord.new(
        mode=BEGINNER,
        level=Level.BEGINNER,
        outcome=Outcome.WON,
        seconds=1.0,
        assists=(),
        ended=1.0,
        board=None,
        moves=None,
        misclick=True,
    )
    assert not won.misclick
    lost = replace(won, outcome=Outcome.LOST)
    assert not lost.misclick


def test_analysis_is_kept() -> None:
    record = replace(make(), analysis={"rules": {"subset": 2}})
    assert GameRecord.from_json(record.to_json()).analysis == {"rules": {"subset": 2}}


def test_a_record_is_full_or_pruned_and_level_records_name_a_level() -> None:
    with pytest.raises(ValueError, match="neither"):
        replace(make(), moves=None)
    with pytest.raises(ValueError, match="neither"):
        replace(make(full=False), board=BOARD)
    with pytest.raises(ValueError, match="level"):
        replace(make(), level=None)
    with pytest.raises(ValueError, match="level"):
        replace(make(mode=Mode(ModeKind.DRILL, "subset")), level=Level.BEGINNER)


def asdict_summary() -> dict[str, Any]:
    return asdict(make().summary)


def _json(**changes: Any) -> dict[str, Any]:
    data = make().to_json()
    data.update(changes)
    return data


@pytest.mark.parametrize(
    "data",
    [
        [],
        _json(version=HISTORY_VERSION + 1),
        {},
        _json(mode={"kind": "nope", "name": "x"}),
        _json(outcome="drawn"),
        _json(assists=["magic"]),
        _json(analysis=[1]),
        _json(started="soon"),
        _json(seconds=True),
        _json(summary={}),
        _json(summary={**asdict_summary(), "moves": -1}),
        _json(summary={**asdict_summary(), "lost": 1}),
        _json(summary={**asdict_summary(), "mean_gap": "1"}),
        _json(summary={**asdict_summary(), "flag_precision": True}),
        _json(summary={**asdict_summary(), "extra": 1}),
        _json(board={"width": 3, "height": 3, "mines": [9], "first_click": 7}),
        _json(board={"width": 3, "height": 3, "mines": [True], "first_click": 7}),
        _json(board={"width": 3, "height": 3, "mines": [0]}),
        _json(moves=[["flag"]]),
        _json(board=None),
        _json(level="nope"),
        _json(misclick=1),
    ],
)
def test_malformed_records_are_rejected(data: Any) -> None:
    with pytest.raises(ValueError):
        GameRecord.from_json(data)


def test_best_holders_per_mode_ignore_assisted_and_unwon_games() -> None:
    drill = Mode(ModeKind.DRILL, "subset")
    records = [
        make(0, seconds=30.0),
        make(1, seconds=20.0),
        make(2, seconds=20.0),
        make(3, seconds=5.0, assists=(AssistKind.PROOF,)),
        make(4, seconds=1.0, outcome=Outcome.LOST),
        make(5, seconds=50.0, mode=Mode.of_level(Level.EXPERT)),
        make(6, seconds=2.0, mode=drill),
    ]
    holders = best_holders(records)
    assert holders == {records[1].id, records[5].id, records[6].id}


def test_history_dir_sits_next_to_the_stats_file(tmp_path: Path) -> None:
    assert history_dir(tmp_path / "x" / "stats.json") == tmp_path / "x" / "history"


def ids(store: HistoryStore) -> list[str]:
    return [r.id for r in store.records()]


def test_append_and_read_back(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path / "history")
    assert list(store.records()) == [] and store.segments() == []
    assert store.stamp() == "0:0:"
    first, second = make(0), make(1)
    store.append(first)
    store.append(second)
    assert list(HistoryStore(tmp_path / "history").records()) == [first, second]
    assert store.stamp() == f"0:2:{second.id}"
    assert HistoryStore(tmp_path / "history").stamp() == store.stamp()


def test_a_truncated_last_line_is_skipped_and_not_extended(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path)
    first = make(0)
    store.append(first)
    with store.current_path.open("ab") as handle:
        handle.write(b'{"version": 1, "id": "cut')
    assert list(HistoryStore(tmp_path).records()) == [first]
    again = HistoryStore(tmp_path)
    second = make(1)
    again.append(second)
    assert list(HistoryStore(tmp_path).records()) == [first, second]


def test_garbage_bytes_do_not_stop_the_reader(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path)
    store.current_path.write_bytes(b"\xff\xfe\n")
    assert list(store.records()) == []


def test_rolling_compresses_the_active_file(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path, roll_size=3, keep=100)
    records = [make(n) for n in range(7)]
    for record in records:
        store.append(record)
    assert [p.name for p in store.segments()] == ["0001.jsonl.xz", "0002.jsonl.xz"]
    assert store.current_path.read_text().count("\n") == 1
    assert ids(HistoryStore(tmp_path)) == [r.id for r in records]
    raw = lzma.decompress(store.segments()[0].read_bytes()).decode()
    assert raw.count("\n") == 3
    assert store.stamp() == f"2:1:{records[-1].id}"
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


def test_a_roll_cut_short_does_not_duplicate_records(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path, roll_size=2, keep=100)
    records = [make(0), make(1)]
    for record in records:
        store.append(record)
    # The segment exists but the active file was never emptied.
    store.current_path.write_text(
        "".join(json.dumps(r.to_json()) + "\n" for r in records)
    )
    assert ids(store) == [r.id for r in records]


def test_rolling_an_empty_file_makes_no_segment(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path)
    store.roll()
    assert store.segments() == []


def test_unreadable_segments_are_skipped(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path, roll_size=1, keep=100)
    kept = make(0)
    store.append(kept)
    (tmp_path / "0002.jsonl.xz").write_bytes(b"not lzma")
    (tmp_path / "0003.jsonl.xz").write_bytes(lzma.compress(b"\xff\xfe"))
    (tmp_path / "notes.txt").write_text("ignored")
    assert list(store.records()) == [kept]


def test_pruning_keeps_the_newest_and_personal_bests(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path, roll_size=4, keep=2)
    times = [30.0, 12.0, 25.0, 40.0, 33.0, 35.0, 31.0, 36.0]
    records = [make(n, seconds=t) for n, t in enumerate(times)]
    for record in records:
        store.append(record)
    stored = list(store.records())
    assert [r.id for r in stored] == [r.id for r in records]
    full = [r.full for r in stored]
    # Rolled twice: 12.0 holds the best; the two newest stay in the active file.
    assert full == [False, True, False, False, False, False, True, True]
    pruned = stored[0]
    assert pruned.summary == records[0].summary and pruned.seconds == 30.0


def test_pruning_does_not_rewrite_segments_that_did_not_change(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path, roll_size=2, keep=100)
    for n in range(4):
        store.append(make(n))
    before = [p.stat().st_mtime_ns for p in store.segments()]
    store.prune()
    assert [p.stat().st_mtime_ns for p in store.segments()] == before


def test_keeping_nothing_still_keeps_the_best(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path, roll_size=2, keep=0)
    records = [make(0, seconds=9.0), make(1, seconds=8.0)]
    for record in records:
        store.append(record)
    assert [r.full for r in store.records()] == [False, True]


def test_clear_removes_everything(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path, roll_size=2)
    for n in range(3):
        store.append(make(n))
    store.clear()
    assert list(store.records()) == [] and store.stamp() == "0:0:"
    store.clear()


def test_fold_counts_only_level_games(tmp_path: Path) -> None:
    drill = Mode(ModeKind.DRILL, "subset")
    stats = Stats.from_records(
        [
            make(0, seconds=30.0),
            make(1, seconds=5.0, mode=drill),
            make(2, seconds=9.0, assists=(AssistKind.HINT_CELL,)),
            make(3, outcome=Outcome.LOST),
            make(4, outcome=Outcome.ABANDONED, full=False),
        ]
    )
    entry = stats.level(Level.BEGINNER)
    assert (entry.played, entry.won, entry.lost, entry.abandoned) == (3, 1, 1, 1)
    assert (entry.assisted_played, entry.assisted_won) == (1, 1)
    assert entry.best_time == 30.0 and entry.current_streak == 0


def recorder(tmp_path: Path, **kwargs: Any) -> StatsRecorder:
    return StatsRecorder(tmp_path / "stats.json", wall=lambda: 5000.0, **kwargs)


def test_recorder_appends_a_full_record_per_game(tmp_path: Path) -> None:
    rec = recorder(tmp_path)
    rec.start(won_game(12.0), Level.BEGINNER)
    rec.mark_assisted(AssistKind.PROOF)
    rec.update(500.0)
    (record,) = rec.history.records()
    assert (record.mode, record.level) == (BEGINNER, Level.BEGINNER)
    assert record.outcome is Outcome.WON and record.seconds == 12.0
    assert record.assists == (AssistKind.PROOF,)
    assert (record.ended, record.started) == (5000.0, 4988.0)
    assert record.board is not None and record.board.first_click == 7
    assert record.moves is not None and record.moves[0].kind is MoveKind.REVEAL
    assert record.summary.opened == 7
    assert load(rec.path).stamp == rec.history.stamp()


def test_lost_and_abandoned_games_are_recorded_with_their_time(tmp_path: Path) -> None:
    rec = recorder(tmp_path)
    lost = new_game()
    lost.reveal(7, 0.0)
    lost.reveal(0, 4.0)
    rec.start(lost, Level.BEGINNER)
    rec.update(99.0)
    playing = new_game()
    playing.reveal(7, 10.0)
    rec.start(playing, Level.BEGINNER)
    rec.start(new_game(), Level.BEGINNER, now=17.0)
    first, second = rec.history.records()
    assert (first.outcome, first.seconds, first.summary.lost) == (
        Outcome.LOST,
        4.0,
        True,
    )
    assert (second.outcome, second.seconds) == (Outcome.ABANDONED, 7.0)


def test_a_game_without_a_complete_move_log_is_recorded_pruned(tmp_path: Path) -> None:
    rec = recorder(tmp_path)
    game = won_game(3.0)
    rec.start(game, Level.BEGINNER)
    game._complete = False
    rec.update(9.0)
    (record,) = rec.history.records()
    assert not record.full and record.summary == Summary()


def test_a_missing_or_stale_cache_is_rebuilt_from_the_history(tmp_path: Path) -> None:
    rec = recorder(tmp_path)
    rec.start(won_game(12.0), Level.BEGINNER)
    rec.update(500.0)
    rec.start(won_game(8.0), Level.BEGINNER)
    rec.update(500.0)
    assert rec.stats.level(Level.BEGINNER).best_time == 8.0
    rec.path.unlink()
    rebuilt = recorder(tmp_path)
    assert rebuilt.stats == rec.stats and rec.path.exists()
    # A cache that disagrees with the history is replaced too.
    stale = Stats()
    stale.stamp = "0:0:"
    from game.stats import save

    save(stale, rec.path)
    assert recorder(tmp_path).stats == rec.stats


def test_an_unwritable_cache_does_not_stop_startup(tmp_path: Path) -> None:
    blocker = tmp_path / "blocked"
    blocker.write_text("a file, not a directory")
    rec = StatsRecorder(blocker / "stats.json")
    assert rec.stats == Stats(stamp="0:0:")


def test_reset_clears_the_history(tmp_path: Path) -> None:
    rec = recorder(tmp_path)
    rec.start(won_game(12.0), Level.BEGINNER)
    rec.update(500.0)
    rec.reset()
    assert list(rec.history.records()) == []
    assert recorder(tmp_path).stats == rec.stats
    assert rec.stats == Stats(stamp="0:0:")


def test_recorder_accepts_another_history(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path / "elsewhere")
    rec = recorder(tmp_path, history=store)
    assert rec.history is store


def test_iterating_records_is_lazy(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path)
    store.append(make(0))
    assert isinstance(store.records(), Iterator)


def test_a_record_in_two_segments_is_returned_once(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path, roll_size=1, keep=100)
    store.append(make(0))
    (tmp_path / "0002.jsonl.xz").write_bytes(store.segments()[0].read_bytes())
    assert len(list(store.records())) == 1


def test_csv_export_has_a_row_per_record_pruned_ones_included(tmp_path: Path) -> None:
    import csv

    from game.export import COLUMNS, write_csv

    records = [
        make(0, assists=(AssistKind.PROOF, AssistKind.UNDO)),
        make(1, outcome=Outcome.LOST, full=False),
        make(2, mode=Mode(ModeKind.DRILL, "subset")),
    ]
    path = tmp_path / "out.csv"
    assert write_csv(records, path) == 3
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert list(rows[0]) == list(COLUMNS)
    assert [r["outcome"] for r in rows] == ["won", "lost", "won"]
    assert rows[0]["assists"] == "proof;undo" and rows[0]["assisted"] == "1"
    assert rows[0]["started"] == "1970-01-01T00:16:30+00:00"
    assert (rows[0]["full"], rows[1]["full"]) == ("1", "0")
    assert rows[0]["clicks"] == "2" and rows[1]["clicks"] == "0"
    assert rows[1]["clicks_per_cell"] == "" and rows[0]["level"] == "beginner"
    assert rows[2]["level"] == "" and rows[2]["mode"] == "drill"


def test_export_history_reports_the_result(tmp_path: Path) -> None:
    from game.export import export_history

    store = HistoryStore(tmp_path / "history")
    path = tmp_path / "out.csv"
    assert export_history(store, path) == "Exported 0 games to out.csv."
    store.append(make(0))
    assert export_history(store, path) == "Exported 1 game to out.csv."
    message = export_history(store, tmp_path / "missing" / "out.csv")
    assert message.startswith("Could not export the history")


def test_a_record_knows_its_minimum_clicks_and_efficiency() -> None:
    # One opening on the bottom row, plus the number on top that no
    # opening reaches; the game used exactly those two clicks.
    won = make().summary
    assert (won.min_clicks, won.efficiency) == (2, 1.0)
    lost = make(outcome=Outcome.LOST).summary
    assert (lost.min_clicks, lost.efficiency) == (2, None)
    assert summarize(MOVES, BOARD.mines, Outcome.WON).efficiency is None


def test_records_from_before_the_new_metrics_still_load() -> None:
    data = make().to_json()
    for name in ("min_clicks", "efficiency"):
        del data["summary"][name]
    summary = GameRecord.from_json(data).summary
    assert (summary.min_clicks, summary.efficiency) == (None, None)
    assert summary.clicks == 2


@pytest.mark.parametrize(
    "changes", [{"min_clicks": -1}, {"min_clicks": 1.5}, {"efficiency": "1"}]
)
def test_the_new_metrics_are_checked(changes: dict[str, Any]) -> None:
    data = _json(summary={**asdict_summary(), **changes})
    with pytest.raises(ValueError):
        GameRecord.from_json(data)


def test_efficiency_is_described_only_when_known() -> None:
    assert describe_efficiency(make().summary) == "min 2 clicks, 100%"
    assert describe_efficiency(make(outcome=Outcome.LOST).summary) == ""
    assert describe_efficiency(Summary()) == ""


def test_mean_efficiency_counts_unassisted_wins_by_mode() -> None:
    drill = Mode(ModeKind.DRILL, "subset")
    fast = make(0)
    slower = make(1)
    # A pruned or lost record has no efficiency; an assisted win is left out.
    others = [
        make(2, full=False),
        make(3, outcome=Outcome.LOST),
        make(4, assists=(AssistKind.HINT_CELL,)),
        make(5, mode=drill),
    ]
    half = replace(slower, summary=replace(slower.summary, efficiency=0.5))
    means = mean_efficiencies([fast, half, *others])
    assert means == {BEGINNER.key: 0.75, drill.key: 1.0}


def test_safe_marks_change_no_metric() -> None:
    noted = (
        Move(MoveKind.MARK, 2, (2,), (), None, 0.5),
        *MOVES,
        Move(MoveKind.UNMARK, 2, (2,), (), None, 99.0),
    )
    assert summarize(noted, BOARD.mines, Outcome.WON) == summarize(
        MOVES, BOARD.mines, Outcome.WON
    )
