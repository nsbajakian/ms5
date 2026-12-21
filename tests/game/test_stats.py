from __future__ import annotations

import json
from pathlib import Path

import pytest

from game import AssistKind, Game, LevelStats, Outcome, Stats, StatsRecorder
from game.stats import RECENT_LIMIT, STATS_VERSION, default_path, load, save
from generator import Level
from tests.fixtures import ONE_TWO_ONE
from tests.game.test_game import fixed

BEGINNER = Level.BEGINNER


def new_game() -> Game:
    return Game(3, 3, 2, lambda click: fixed(ONE_TWO_ONE))


def won_game(seconds: float) -> Game:
    game = new_game()
    game.reveal(7, 100.0)
    game.reveal(1, 100.0 + seconds)
    return game


def test_default_path_per_platform(tmp_path: Path) -> None:
    home = tmp_path
    assert default_path("darwin", {}, home) == (
        home / "Library" / "Application Support" / "ms5" / "stats.json"
    )
    assert default_path("win32", {"APPDATA": "C:/AppData"}, home) == Path(
        "C:/AppData/ms5/stats.json"
    )
    assert default_path("win32", {}, home) == (
        home / "AppData" / "Roaming" / "ms5" / "stats.json"
    )
    assert default_path("linux", {"XDG_DATA_HOME": "/data"}, home) == Path(
        "/data/ms5/stats.json"
    )
    assert default_path("linux", {}, home) == (
        home / ".local" / "share" / "ms5" / "stats.json"
    )
    override = {"MS5_STATS": str(tmp_path / "x.json")}
    assert default_path("darwin", override, home) == tmp_path / "x.json"
    assert default_path().name == "stats.json"


def test_record_wins_losses_and_streaks() -> None:
    stats = Stats()
    first = stats.record(BEGINNER, Outcome.WON, 30.0, assisted=False)
    assert first.new_best
    assert not stats.record(BEGINNER, Outcome.WON, 40.0, assisted=False).new_best
    assert stats.record(BEGINNER, Outcome.WON, 20.0, assisted=False).new_best
    entry = stats.level(BEGINNER)
    assert (entry.played, entry.won, entry.current_streak, entry.best_streak) == (
        3,
        3,
        3,
        3,
    )
    assert entry.best_time == 20.0
    assert entry.recent_times == [30.0, 40.0, 20.0]
    stats.record(BEGINNER, Outcome.LOST, None, assisted=False)
    stats.record(BEGINNER, Outcome.ABANDONED, None, assisted=False)
    assert (entry.lost, entry.abandoned, entry.current_streak) == (1, 1, 0)
    assert entry.best_streak == 3
    assert entry.win_rate == 3 / 5
    assert LevelStats().win_rate is None
    # A win without a time (never produced by the recorder) still counts.
    stats.record(BEGINNER, Outcome.WON, None, assisted=False)
    assert entry.won == 4 and entry.best_time == 20.0


def test_recent_times_are_capped() -> None:
    stats = Stats()
    for second in range(RECENT_LIMIT + 3):
        stats.record(BEGINNER, Outcome.WON, float(second + 1), assisted=False)
    recent = stats.level(BEGINNER).recent_times
    assert len(recent) == RECENT_LIMIT
    assert recent[-1] == RECENT_LIMIT + 3


def test_assisted_games_never_touch_records() -> None:
    stats = Stats()
    stats.record(BEGINNER, Outcome.WON, 50.0, assisted=False)
    record = stats.record(BEGINNER, Outcome.WON, 1.0, assisted=True)
    stats.record(BEGINNER, Outcome.LOST, None, assisted=True)
    assert not record.new_best and record.assisted
    entry = stats.level(BEGINNER)
    assert (entry.assisted_played, entry.assisted_won) == (2, 1)
    assert (entry.played, entry.won, entry.current_streak) == (1, 1, 1)
    assert entry.best_time == 50.0
    assert entry.recent_times == [50.0]


def test_save_load_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "stats.json"
    stats = Stats()
    stats.record(BEGINNER, Outcome.WON, 12.5, assisted=False)
    stats.record(Level.EXPERT, Outcome.LOST, None, assisted=True)
    save(stats, path)
    assert json.loads(path.read_text())["version"] == STATS_VERSION
    assert load(path) == stats
    assert [p.name for p in path.parent.iterdir()] == ["stats.json"]


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"version": 99, "levels": {}}',
        '{"version": 1, "levels": {}}',
        '{"version": 2, "stamp": "", "levels": []}',
        '{"version": 2, "stamp": 3, "levels": {}}',
        '{"version": 2, "stamp": "", "levels": {"nope": {}}}',
        '{"version": 2}',
    ],
)
def test_bad_files_load_empty(tmp_path: Path, text: str) -> None:
    path = tmp_path / "stats.json"
    path.write_text(text)
    assert load(path) == Stats()
    assert load(tmp_path / "missing.json") == Stats()


def _entry(**changes: object) -> dict[str, object]:
    data: dict[str, object] = {
        "played": 1,
        "won": 1,
        "lost": 0,
        "abandoned": 0,
        "current_streak": 1,
        "best_streak": 1,
        "best_time": 3,
        "recent_times": [3],
        "assisted_played": 0,
        "assisted_won": 0,
    }
    data.update(changes)
    return data


def test_level_entry_validation() -> None:
    assert LevelStats.from_json(_entry()).best_time == 3.0
    assert LevelStats.from_json(_entry(best_time=None)).best_time is None
    for bad in (
        _entry(played=-1),
        _entry(won=True),
        _entry(best_time="fast"),
        _entry(recent_times="3"),
        _entry(recent_times=["3"]),
    ):
        with pytest.raises(ValueError):
            LevelStats.from_json(bad)


def test_failed_save_keeps_the_old_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "stats.json"
    save(Stats(), path)
    before = path.read_text()

    def explode(*_args: object, **_kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("game.files.os.replace", explode)
    stats = Stats()
    stats.record(BEGINNER, Outcome.WON, 1.0, assisted=False)
    with pytest.raises(OSError):
        save(stats, path)
    assert path.read_text() == before
    assert [p.name for p in tmp_path.iterdir()] == ["stats.json"]


def test_recorder_counts_a_win_once(tmp_path: Path) -> None:
    path = tmp_path / "stats.json"
    recorder = StatsRecorder(path)
    assert recorder.update(0.0) is None  # no game yet
    game = won_game(seconds=12.0)
    assert recorder.start(game, BEGINNER) is None
    record = recorder.update(500.0)
    assert record is not None
    assert (record.outcome, record.seconds, record.new_best) == (
        Outcome.WON,
        12.0,
        True,
    )
    assert recorder.update(600.0) is None
    assert load(path).level(BEGINNER).best_time == 12.0


def test_recorder_losses_abandons_and_assists(tmp_path: Path) -> None:
    recorder = StatsRecorder(tmp_path / "stats.json")
    lost = new_game()
    lost.reveal(7, 0.0)
    lost.reveal(0, 1.0)
    recorder.start(lost, BEGINNER)
    record = recorder.update(2.0)
    assert record is not None and record.outcome is Outcome.LOST
    assert record.seconds is None
    # Abandoned: replaced while playing with cells opened.
    playing = new_game()
    playing.reveal(7, 0.0)
    recorder.start(playing, BEGINNER)
    abandoned = recorder.start(new_game(), BEGINNER)
    assert abandoned is not None and abandoned.outcome is Outcome.ABANDONED
    # Not abandoned: never clicked.
    assert recorder.start(new_game(), BEGINNER) is None
    # Assisted games are counted separately.
    recorder.start(won_game(5.0), BEGINNER)
    assert not recorder.assisted
    recorder.mark_assisted(AssistKind.HINT_CELL)
    assert recorder.assisted
    assert recorder.assists == {AssistKind.HINT_CELL}
    assisted = recorder.update(9.0)
    assert assisted is not None and assisted.assisted and not assisted.new_best
    # Loaded games start out assisted.
    recorder.start(new_game(), BEGINNER, assisted=True)
    assert recorder.assists == {AssistKind.LOADED}
    entry = recorder.stats.level(BEGINNER)
    assert (entry.played, entry.lost, entry.abandoned) == (2, 1, 1)
    assert (entry.assisted_played, entry.assisted_won) == (1, 1)
    assert entry.best_time is None


def test_recorder_skips_custom_boards_and_resets(tmp_path: Path) -> None:
    path = tmp_path / "stats.json"
    recorder = StatsRecorder(path)
    recorder.start(won_game(3.0), None)
    assert recorder.update(9.0) is None
    assert recorder.update(9.0) is None
    assert list(recorder.history.records()) == []
    recorder.start(won_game(3.0), BEGINNER)
    recorder.update(9.0)
    assert load(path).levels
    recorder.reset()
    assert load(path).levels == {}
    assert recorder.stats.levels == {}


def test_only_the_current_version_loads(tmp_path: Path) -> None:
    path = tmp_path / "stats.json"
    levels = {"beginner": _entry()}
    path.write_text(json.dumps({"version": 2, "stamp": "s", "levels": levels}))
    assert load(path).level(BEGINNER).played == 1
    assert load(path).stamp == "s"
    for version in (1, 99):
        data = {"version": version, "stamp": "s", "levels": levels}
        path.write_text(json.dumps(data))
        assert load(path) == Stats()
        with pytest.raises(ValueError, match="Unsupported"):
            Stats.from_json(data)


def test_new_statistics_start_at_zero(tmp_path: Path) -> None:
    empty = LevelStats()
    assert (empty.current_streak, empty.best_streak) == (0, 0)
    assert not StatsRecorder(tmp_path / "stats.json").assisted
    assert not StatsRecorder(tmp_path / "stats.json").recorded


def test_only_a_timed_win_sets_a_best() -> None:
    stats = Stats()
    for outcome, seconds in (
        (Outcome.LOST, None),
        (Outcome.ABANDONED, None),
        (Outcome.WON, None),
    ):
        assert not stats.record(BEGINNER, outcome, seconds, assisted=False).new_best
    assert stats.level(BEGINNER).best_time is None
    assert stats.record(BEGINNER, Outcome.WON, 9.0, assisted=False).new_best


def test_the_last_ten_times_are_kept() -> None:
    assert RECENT_LIMIT == 10


def test_a_numeric_string_is_not_a_best_time() -> None:
    with pytest.raises(ValueError, match="best_time"):
        LevelStats.from_json(_entry(best_time="3"))


def test_equalling_the_best_time_is_not_a_new_best() -> None:
    stats = Stats()
    stats.record(BEGINNER, Outcome.WON, 30.0, assisted=False)
    again = stats.record(BEGINNER, Outcome.WON, 30.0, assisted=False)
    assert not again.new_best
    assert not again.assisted


def test_save_creates_every_missing_directory(tmp_path: Path) -> None:
    path = tmp_path / "a" / "b" / "stats.json"
    save(Stats(), path)
    assert path.exists()
