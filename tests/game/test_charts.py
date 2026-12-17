"""Chart data: which games count, each chart's series and the axes."""

from __future__ import annotations

from dataclasses import replace

import pytest

from game import (
    AssistKind,
    ChartKind,
    GameRecord,
    Mode,
    ModeKind,
    Outcome,
    build_charts,
    mode_choices,
)
from game.charts import (
    HISTORY_CHARTS,
    Chart,
    Series,
    build_chart,
    counted,
    nice_ticks,
)
from game.skills import RuleResult, SkillReport
from generator import Level
from solver import Rule
from tests.game.test_bests import BEGINNER, make

DRILL = Mode(ModeKind.DRILL, "Zero")


def analyzed(record: GameRecord, **rules: tuple[int, int, float]) -> GameRecord:
    report = SkillReport({Rule(name): RuleResult(*r) for name, r in rules.items()})
    return replace(record, analysis=report.to_json())


def chart(kind: ChartKind, games: list[GameRecord], limit: int | None = None) -> Chart:
    return build_chart(kind, games, limit)


def by_label(c: Chart) -> dict[str, Series]:
    return {s.label: s for s in c.series}


def test_modes_are_listed_once_with_labels() -> None:
    records = [make(), make(mode=DRILL), make()]
    choices = mode_choices(records)
    assert [(c.key, c.label) for c in choices] == [
        ("level:beginner", "Beginner"),
        ("drill:Zero", "Zero drill"),
    ]
    assert mode_choices([]) == []


def test_counted_keeps_unassisted_games_of_the_mode() -> None:
    records = [
        make(),
        make(mode=DRILL),
        make(assists=(AssistKind.HINT_CELL,)),
        make(outcome=Outcome.ABANDONED),
    ]
    assert counted(records, "level:beginner") == [records[0], records[3]]


def test_win_rate_is_rolling_and_counts_abandoned_as_played() -> None:
    games = [
        make(outcome=Outcome.WON),
        make(outcome=Outcome.LOST),
        make(outcome=Outcome.ABANDONED),
        make(outcome=Outcome.WON),
    ]
    c = chart(ChartKind.WIN_RATE, games)
    assert c.series[0].points == (
        (1.0, 100.0),
        (2.0, 50.0),
        (3.0, pytest.approx(100 / 3)),
        (4.0, 50.0),
    )
    assert c.y_range == (0.0, 100.0)
    assert c.y_ticks == (0.0, 25.0, 50.0, 75.0, 100.0)
    assert c.x_range == (1.0, 4.0)
    assert c.x_ticks == (1.0, 2.0, 3.0, 4.0)
    assert c.has_data


def test_win_rate_window_forgets_old_games() -> None:
    games = [make(outcome=Outcome.LOST)] + [make() for _ in range(20)]
    points = chart(ChartKind.WIN_RATE, games).series[0].points
    assert points[19][1] == pytest.approx(100 * 19 / 20)
    assert points[20][1] == 100.0


def test_range_keeps_game_numbers() -> None:
    games = [make(seconds=float(s)) for s in range(1, 31)]
    c = chart(ChartKind.WIN_RATE, games, limit=20)
    assert c.series[0].points[0][0] == 11.0
    assert c.x_range == (11.0, 30.0)
    assert chart(ChartKind.WIN_RATE, games, limit=100).x_range == (1.0, 30.0)


def test_times_show_wins_and_the_best_so_far() -> None:
    games = [
        make(seconds=30.0),
        make(outcome=Outcome.LOST, seconds=5.0),
        make(seconds=40.0),
        make(seconds=20.0),
    ]
    c = chart(ChartKind.TIMES, games)
    series = by_label(c)
    assert series["Time (s)"].points == ((1.0, 30.0), (3.0, 40.0), (4.0, 20.0))
    best = series["Best so far"]
    assert best.step
    assert best.points == ((1.0, 30.0), (3.0, 30.0), (4.0, 20.0))
    assert c.y_range == (0.0, 40.0)
    assert c.y_ticks == (0.0, 10.0, 20.0, 30.0, 40.0)


def test_streaks_go_up_for_wins_and_down_for_the_rest() -> None:
    games = [
        make(),
        make(),
        make(outcome=Outcome.LOST),
        make(outcome=Outcome.ABANDONED),
        make(),
    ]
    c = chart(ChartKind.STREAKS, games)
    series = by_label(c)
    assert [y for _, y in series["Win streak"].points] == [1, 2, 0, 0, 1]
    assert [y for _, y in series["Games without a win"].points] == [0, 0, -1, -2, 0]
    assert c.y_range == (-2.0, 2.0)
    assert all(t == int(t) for t in c.y_ticks)


def test_rule_misses_use_each_games_analysis() -> None:
    games = [
        analyzed(make(), Subset=(3, 1, 4.0), Zero=(2, 0, 1.0)),
        make(),  # no analysis: skipped, but it keeps its game number
        analyzed(make(), Subset=(1, 1, 2.0)),
        analyzed(make(), Overlap=(0, 2, 0.0)),
    ]
    c = chart(ChartKind.RULES, games)
    series = by_label(c)
    assert list(series) == ["Subset", "Overlap"]  # tied; Zero never missed
    assert series["Subset"].points == (
        (1.0, 25.0),
        (3.0, pytest.approx(100 / 3)),
        (4.0, pytest.approx(100 / 3)),  # still in the window
    )
    assert series["Overlap"].points == ((4.0, 100.0),)
    assert c.y_range == (0.0, 100.0)


def test_rule_misses_keep_the_worst_five_and_roll_over_a_window() -> None:
    names = ["Zero", "Full", "Subset", "Overlap", "Region", "Global"]
    rules = {name: (1, i + 1, 0.0) for i, name in enumerate(names)}
    c = chart(ChartKind.RULES, [analyzed(make(), **rules)])
    assert [s.label for s in c.series] == [
        "Global",
        "Region",
        "Overlap",
        "Subset",
        "Full",
    ]
    old = analyzed(make(), Zero=(0, 1, 0.0))
    newer = [analyzed(make(), Zero=(1, 0, 0.0)) for _ in range(20)]
    points = chart(ChartKind.RULES, [old, *newer]).series[0].points
    assert points[19][1] == pytest.approx(100 / 20)
    assert points[20][1] == 0.0


def test_rule_misses_are_empty_without_misses() -> None:
    c = chart(ChartKind.RULES, [analyzed(make(), Zero=(2, 0, 1.0)), make()])
    assert not c.has_data
    assert c.series == ()
    assert "No missed" in c.empty


def test_splits_come_from_full_won_games_only() -> None:
    games = [
        make(times=(0.0, 2.0, 5.0)),
        make(full=False),
        make(outcome=Outcome.LOST),
        make(times=(0.0, 3.0, 6.0)),
    ]
    series = by_label(chart(ChartKind.SPLITS, games))
    assert [x for x, _ in series["25%"].points] == [1.0, 4.0]
    assert series["50%"].points[0][0] == 1.0
    assert all(len(s.points) <= 2 for s in series.values())


def test_splits_skip_unreached_fractions() -> None:
    games = [make(times=(0.0, 2.0, 5.0))]
    c = chart(ChartKind.SPLITS, games)
    assert c.has_data
    c = chart(ChartKind.SPLITS, [make(full=False)])
    assert not c.has_data
    assert c.empty == "No won games with moves yet."


def test_no_games_and_one_game() -> None:
    for kind in HISTORY_CHARTS:
        c = chart(kind, [])
        assert not c.has_data
        assert c.x_range == (0.5, 1.5)
        assert c.x_ticks == (1.0,)
        assert c.y_range[0] < c.y_range[1]
    single = chart(ChartKind.TIMES, [make(seconds=12.0)])
    assert single.x_range == (0.5, 1.5)
    assert single.y_range[1] >= 12.0
    instant = chart(ChartKind.TIMES, [make(seconds=0.0)])
    assert instant.y_range == (0.0, 1.0)


def test_build_charts_gives_every_kind_for_one_mode() -> None:
    charts = build_charts([make(), make(mode=DRILL)], "drill:Zero")
    assert [c.kind for c in charts] == list(HISTORY_CHARTS)
    assert charts[0].series[0].points == ((1.0, 100.0),)
    assert Mode.of_level(Level.BEGINNER) == BEGINNER


@pytest.mark.parametrize(
    ("low", "high", "integer", "expected"),
    [
        (0, 100, False, (0, 20, 40, 60, 80, 100)),
        (0, 7, False, (0, 2, 4, 6)),
        (0, 1, False, (0, 0.2, 0.4, 0.6, 0.8, 1)),
        (0, 3, True, (0, 1, 2, 3)),
        (1, 30, True, (10, 20, 30)),
        (-2, 2, True, (-2, -1, 0, 1, 2)),
    ],
)
def test_nice_ticks(
    low: float, high: float, integer: bool, expected: tuple[float, ...]
) -> None:
    assert nice_ticks(low, high, integer=integer) == pytest.approx(expected)
