"""Per-mode records: fewest clicks, best efficiency and no-flag runs."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from game import (
    AssistKind,
    GameRecord,
    Mode,
    ModeKind,
    ModeRecords,
    Outcome,
    RecordBook,
    StatsRecorder,
    Summary,
    describe_records,
)
from game.mode_records import RECORD_COLUMNS
from game.training import DRILLS
from generator import Level
from solver import Rule

BEGINNER = Mode.of_level(Level.BEGINNER)
EXPERT = Mode.of_level(Level.EXPERT)
NO_CHORD = Mode.without_chords(Level.BEGINNER)
CUSTOM = Mode(ModeKind.CUSTOM, "Spiral")


def game(
    outcome: Outcome = Outcome.WON,
    *,
    clicks: int = 20,
    flags: int = 0,
    efficiency: float | None = 0.8,
    seconds: float = 30.0,
    mode: Mode = BEGINNER,
    assists: tuple[AssistKind, ...] = (),
) -> GameRecord:
    level = Level(mode.name) if mode.kind is ModeKind.LEVEL else None
    record = GameRecord.new(
        mode=mode,
        level=level,
        outcome=outcome,
        seconds=seconds,
        assists=assists,
        ended=1000.0,
        board=None,
        moves=None,
    )
    summary = Summary(
        moves=clicks + flags,
        clicks=clicks,
        flags_placed=flags,
        efficiency=efficiency if outcome is Outcome.WON else None,
    )
    return replace(record, summary=summary)


def test_wins_set_the_records_and_beating_them_is_news() -> None:
    entry = ModeRecords("Beginner")
    # The first win sets every record, but there is nothing to beat.
    assert entry.add(game(clicks=20, efficiency=0.8, seconds=40)) == ()
    assert entry.row() == ("Beginner", "1/1", "40.0 s", "20", "80%", "1/1", "0", "-")
    assert entry.add(game(clicks=15, efficiency=0.9, seconds=50)) == (
        "fewest clicks 15 (was 20)",
        "best efficiency 90% (was 80%)",
        "2 wins in a row without flags",
    )
    assert entry.best_time == 40
    # Worse wins change no record; the run goes on.
    assert entry.add(game(clicks=30, efficiency=0.5, seconds=20)) == (
        "3 wins in a row without flags",
    )
    assert entry.row() == ("Beginner", "3/3", "20.0 s", "15", "90%", "3/3", "0", "-")
    assert len(entry.row()) == len(RECORD_COLUMNS)


def test_anything_but_a_flagless_win_ends_the_run() -> None:
    entry = ModeRecords("Beginner")
    for outcome in (Outcome.WON, Outcome.LOST, Outcome.WON, Outcome.ABANDONED):
        entry.add(game(outcome))
    assert (entry.flagless_run, entry.best_flagless_run) == (0, 1)
    entry.add(game())
    entry.add(game(flags=2))
    assert (entry.flagless_run, entry.best_flagless_run) == (0, 1)
    assert (entry.played, entry.won) == (6, 4)


def test_unknown_summaries_set_no_click_records() -> None:
    entry = ModeRecords("Beginner")
    entry.add(game())
    # A win without a known summary ends the run and sets no records.
    assert entry.add(game(clicks=0, efficiency=None)) == ()
    assert entry.row() == ("Beginner", "2/2", "30.0 s", "20", "80%", "1/0", "0", "-")
    # Efficiency is unknown in records from before it was kept.
    fresh = ModeRecords("Expert")
    assert fresh.add(game(efficiency=None)) == ()
    assert fresh.row()[3:5] == ("20", "-")
    assert ModeRecords("Empty").row() == (
        "Empty",
        "0/0",
        "-",
        "-",
        "-",
        "0/0",
        "0",
        "-",
    )


def test_the_book_reads_the_history_once_and_skips_assisted_games() -> None:
    history = [
        game(mode=CUSTOM, clicks=9),
        game(clicks=20),
        game(clicks=5, assists=(AssistKind.AUTO_STEP,)),
        game(mode=NO_CHORD, clicks=40),
        game(mode=EXPERT, clicks=300),
        game(mode=DRILLS[Rule.SUBSET].mode),
        game(mode=Mode(ModeKind.NOCHORD, "odd")),
    ]
    calls = []

    def loader() -> list[GameRecord]:
        calls.append(1)
        return history

    book = RecordBook(loader)
    beginner = book.get(BEGINNER.key)
    assert beginner is not None and beginner.fewest_clicks == 20
    assert book.get("level:master") is None
    # Levels, then levels without chording, then the rest as first played.
    assert [row[0] for row in book.rows()] == [
        "Beginner",
        "Expert",
        "Beginner, no chording",
        "Custom: Spiral",
        "Subset drill",
        "Odd, no chording",
    ]
    assert book.add(game(clicks=10, flags=1)) == ("fewest clicks 10 (was 20)",)
    assert book.add(game(clicks=1, assists=(AssistKind.AUTO_STEP,))) == ()
    assert calls == [1]


def test_a_new_record_already_in_the_history_is_counted_once() -> None:
    newest = game(clicks=10, flags=1)
    book = RecordBook(lambda: [game(clicks=20), newest])
    assert book.add(newest) == ("fewest clicks 10 (was 20)",)
    entry = book.get(BEGINNER.key)
    assert entry is not None and entry.played == 2


def test_the_notice_lists_what_was_beaten() -> None:
    assert describe_records(()) == ""
    assert describe_records(["a"]) == "New record: a."
    assert describe_records(["a", "b"]) == "New records: a; b."


def test_the_recorder_keeps_the_book_and_reset_clears_it(tmp_path: Path) -> None:
    recorder = StatsRecorder(tmp_path / "stats.json")
    for record in (game(clicks=20), game(clicks=12, flags=1)):
        recorder.history.append(record)
        for listener in recorder.listeners:
            listener(record)
    assert recorder.last_records == ("fewest clicks 12 (was 20)",)
    assert recorder.records.rows()[0][3] == "12"
    recorder.reset()
    assert recorder.last_records == ()
    assert recorder.records.rows() == []


def test_misclicks_are_counted_per_mode() -> None:
    entry = ModeRecords("Beginner")
    entry.add(replace(game(Outcome.LOST), misclick=True))
    entry.add(game(Outcome.LOST))
    assert entry.row()[-2] == "1"
