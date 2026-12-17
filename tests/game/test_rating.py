"""Skill ratings per rule, folded from the analyzed history, and their chart."""

from __future__ import annotations

from dataclasses import replace
from types import MappingProxyType

import pytest

from game import AssistKind, ChartKind, GameRecord, Mode, ModeKind
from game.charts import DOT_LIMIT, RATING_SPAN, rating_chart
from game.rating import (
    HALF_WEIGHT,
    MASTERED,
    PAR,
    PROVISIONAL,
    RATING_COLUMNS,
    TREND_GAMES,
    K,
    Ratings,
    RuleRating,
    expected,
    rate,
    rating_lines,
    updated,
)
from game.skills import RuleResult
from solver import Rule
from tests.game.test_bests import make
from tests.game.test_charts import analyzed


def game(
    ended: float = 1000.0, assisted: bool = False, **rules: tuple[int, int, float]
) -> GameRecord:
    assists = (AssistKind.HINT_CELL,) if assisted else ()
    record = make(assists=assists, mode=Mode(ModeKind.DRILL, "Zero"))
    return replace(analyzed(record, **rules), ended=ended)


def rating(rule: Rule, value: float, games: int = PROVISIONAL) -> RuleRating:
    return RuleRating(rule, value, games, 10, 9, 0.0)


def test_the_expected_share_follows_the_rating() -> None:
    assert expected(PAR) == 0.5
    assert expected(1882) == pytest.approx(0.9, abs=0.001)
    assert expected(MASTERED) == pytest.approx(0.97, abs=0.001)
    assert expected(PAR - 400) == pytest.approx(1 / 11)


def test_a_game_moves_the_rating_by_its_score_and_weight() -> None:
    weight = 10 / (10 + HALF_WEIGHT)
    assert updated(PAR, RuleResult(found=10)) == PAR + K * weight * 0.5
    assert updated(PAR, RuleResult(missed=10)) == PAR - K * weight * 0.5
    assert updated(PAR, RuleResult(found=5, missed=5)) == PAR
    # One chance counts little next to many.
    one = updated(PAR, RuleResult(found=1)) - PAR
    many = updated(PAR, RuleResult(found=40)) - PAR
    assert 0 < one < many / 5
    # Finding what the rating expects changes nothing.
    assert updated(1882, RuleResult(found=9, missed=1)) == pytest.approx(1882, abs=0.1)


def test_only_unassisted_analyzed_games_with_a_chance_count() -> None:
    records = [
        game(Zero=(10, 0, 1.0)),
        game(assisted=True, Zero=(0, 10, 1.0)),
        make(),  # no report
        game(Zero=(0, 0, 0.0), Subset=(1, 1, 1.0)),
    ]
    ratings = rate(records)
    assert list(ratings.rules) == [Rule.ZERO, Rule.SUBSET]
    zero = ratings.rules[Rule.ZERO]
    assert (zero.games, zero.chances, zero.found) == (1, 10, 10)
    assert zero.rating == updated(PAR, RuleResult(found=10))
    assert zero.trend == zero.rating - PAR
    assert ratings.rules[Rule.SUBSET].rating == PAR


def test_rules_come_easiest_first_and_games_before_a_time_only() -> None:
    records = [
        game(ended=10.0, Subset=(2, 0, 1.0)),
        game(ended=20.0, Zero=(1, 0, 1.0)),
    ]
    assert list(rate(records).rules) == [Rule.ZERO, Rule.SUBSET]
    assert list(rate(records, before=20.0).rules) == [Rule.SUBSET]
    assert rate(records, before=10.0) == Ratings()


def test_the_trend_covers_the_last_games_of_the_rule() -> None:
    records = [game(Zero=(10, 0, 1.0)) for _ in range(TREND_GAMES + 2)]
    lines = rating_lines(records)[1][Rule.ZERO]
    zero = rate(records).rules[Rule.ZERO]
    assert zero.trend == pytest.approx(lines[-1][1] - lines[1][1])
    assert zero.games == TREND_GAMES + 2
    assert not zero.provisional


def test_a_rating_with_few_games_is_marked_new() -> None:
    assert rating(Rule.ZERO, 1580.4, PROVISIONAL - 1).text == "1580 (new)"
    assert rating(Rule.ZERO, 1734.6).text == "1735"


def test_the_weakest_rules_skip_mastered_ones_for_unmet_ones() -> None:
    ratings = Ratings(
        MappingProxyType(
            {
                Rule.ZERO: rating(Rule.ZERO, MASTERED + 50),
                Rule.FULL: rating(Rule.FULL, 1800),
                Rule.SUBSET: rating(Rule.SUBSET, 1700),
                Rule.OVERLAP: rating(Rule.OVERLAP, 1700),
                Rule.GLOBAL: rating(Rule.GLOBAL, MASTERED),
            }
        )
    )
    # Ties go to the easier rule; unmet rules come before mastered ones.
    assert ratings.weakest(6) == (
        Rule.SUBSET,
        Rule.OVERLAP,
        Rule.FULL,
        Rule.REGION,
        Rule.GLOBAL,
        Rule.ZERO,
    )
    assert ratings.weakest() == (Rule.SUBSET, Rule.OVERLAP)
    assert Ratings().weakest() == (Rule.ZERO, Rule.FULL)


def test_rows_give_every_rule_for_the_table() -> None:
    records = [game(Zero=(9, 1, 1.0))]
    rows = rate(records).rows()
    assert len(RATING_COLUMNS) == len(rows[0])
    assert [row[0] for row in rows] == [rule.value for rule in Rule]
    value = updated(PAR, RuleResult(9, 1))
    assert rows[0] == ("Zero", f"{value:.0f} (new)", f"{value - PAR:+.0f}", "1", "90%")
    assert rows[1] == ("Full", "-", "-", "0", "-")


def test_lines_number_the_counted_games() -> None:
    records = [
        game(Zero=(3, 0, 1.0)),
        game(assisted=True, Zero=(3, 0, 1.0)),
        game(Subset=(1, 0, 1.0)),
        game(Zero=(0, 2, 1.0)),
    ]
    count, lines = rating_lines(records)
    assert count == 3
    assert [x for x, _ in lines[Rule.ZERO]] == [1.0, 3.0]
    assert [x for x, _ in lines[Rule.SUBSET]] == [2.0]
    assert rating_lines([]) == (0, {})


# The chart.


def test_the_chart_is_empty_without_analyzed_games() -> None:
    chart = rating_chart([make()])
    assert chart.kind is ChartKind.RATINGS
    assert not chart.has_data
    assert "No analyzed games" in chart.empty
    assert chart.y_range[1] - chart.y_range[0] >= RATING_SPAN


def test_the_chart_has_a_line_per_rule_over_the_games() -> None:
    records = [game(Zero=(10, 0, 1.0), Subset=(0, 3, 1.0)) for _ in range(3)]
    chart = rating_chart(records)
    assert [s.label for s in chart.series] == ["Zero", "Subset"]
    assert chart.x_range == (1.0, 3.0)
    low, high = chart.y_range
    assert all(low <= y <= high for s in chart.series for _, y in s.points)
    assert all(s.dots for s in chart.series)


def test_a_range_keeps_the_newest_games_and_drops_empty_lines() -> None:
    records = [game(Subset=(1, 0, 1.0))] + [
        game(Zero=(5, 0, 1.0)) for _ in range(DOT_LIMIT + 1)
    ]
    chart = rating_chart(records, 20)
    assert [s.label for s in chart.series] == ["Zero"]
    assert chart.x_range[0] == len(records) - 19
    assert chart.series[0].dots
    assert not rating_chart(records).series[0].dots
