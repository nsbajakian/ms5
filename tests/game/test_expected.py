"""Expected time: the fit of win times against the board's proof."""

from __future__ import annotations

import math
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from analysis import ProofMetrics
from game import GameRecord, Mode, Outcome, RecordBook, Summary
from game.expected import (
    MIN_WINS,
    PACE_WINDOW,
    Pace,
    TimeFit,
    describe_expected,
    features,
)
from game.history import BoardRecord, summarize
from generator import Level
from solver import Rule, Tier
from tests.game.test_session import Harness

BEGINNER = Mode.of_level(Level.BEGINNER)


def _as_json(item: Summary) -> dict[str, object]:
    return asdict(item)


def summary(clicks: int = 20, t1: int = 0, depth: int = 5) -> Summary:
    return Summary(
        clicks=clicks,
        min_clicks=clicks,
        steps_t0=20,
        steps_t1=t1,
        steps_t2=0,
        steps_t3=1,
        proof_depth=depth,
    )


def test_features_are_scaled_with_an_intercept() -> None:
    assert features(summary(clicks=50, t1=5, depth=20)) == (
        1.0,
        0.5,
        0.2,
        0.5,
        1.0,
        2.0,
    )


@pytest.mark.parametrize(
    "field",
    ["min_clicks", "steps_t0", "steps_t1", "steps_t2", "steps_t3", "proof_depth"],
)
def test_features_need_every_field(field: str) -> None:
    unknown = Summary.from_json({**_as_json(summary()), field: None})
    assert features(unknown) is None


def test_the_fit_waits_for_enough_wins_then_learns_the_trend() -> None:
    fit = TimeFit()
    # Time doubles with every 50 minimum clicks.
    for i in range(MIN_WINS):
        clicks = 10 + 10 * i
        x = features(summary(clicks=clicks))
        assert x is not None
        assert fit.predict(x) is None
        fit.add(x, 20 * 2 ** (clicks / 50))
    x = features(summary(clicks=60))
    assert x is not None
    predicted = fit.predict(x)
    assert predicted is not None and predicted == pytest.approx(20 * 2**1.2, rel=0.05)


def test_pace_compares_each_win_with_the_wins_before_it() -> None:
    pace = Pace()
    assert pace.pace is None
    for _ in range(MIN_WINS):
        assert pace.add(summary(), 30.0) is None
    expected = pace.add(summary(), 60.0)
    assert expected == pytest.approx(30.0) and pace.last_expected == expected
    assert pace.pace == pytest.approx(2.0)
    assert pace.add(replace(summary(), min_clicks=None), 30.0) is None
    assert pace.last_expected is None
    assert pace.add(summary(), 0.0) is None
    for _ in range(PACE_WINDOW):
        pace.add(summary(), 31.0)
    assert len(pace.ratios) == PACE_WINDOW and pace.pace is not None
    assert pace.pace < 1.1


@pytest.mark.parametrize(
    ("seconds", "text"),
    [
        (88.0, "expected 100.0 s, 12% faster"),
        (130.0, "expected 100.0 s, 30% slower"),
        (100.2, "expected 100.0 s, right on it"),
    ],
)
def test_describe_expected(seconds: float, text: str) -> None:
    assert describe_expected(seconds, 100.0) == text


def win(
    seconds: float = 30.0, assisted: bool = False, outcome: Outcome = Outcome.WON
) -> GameRecord:
    from game import AssistKind

    record = GameRecord.new(
        mode=BEGINNER,
        level=Level.BEGINNER,
        outcome=outcome,
        seconds=seconds,
        assists=(AssistKind.HINT_CELL,) if assisted else (),
        ended=1000.0,
        board=None,
        moves=None,
    )
    return replace(record, summary=summary())


def test_the_record_book_keeps_the_last_win_expected_time() -> None:
    book = RecordBook(list)
    for _ in range(MIN_WINS):
        book.add(win())
        assert book.last_expected is None
    book.add(win(40.0))
    assert book.last_expected == pytest.approx(30.0)
    assert book.rows()[0][-1] == "133%"
    book.add(win(assisted=True))
    assert book.last_expected is None
    book.add(win(outcome=Outcome.LOST))
    assert book.last_expected is None


def _metrics() -> ProofMetrics:
    return ProofMetrics(
        steps_by_tier={Tier.T0: 7, Tier.T1: 3, Tier.T2: 0, Tier.T3: 1},
        steps_by_rule={Rule.ZERO: 7},
        max_tier=Tier.T3,
        deduction_count=11,
        proof_depth=4,
        mean_available_deductions=1.0,
    )


def test_a_record_keeps_its_proof_counts() -> None:
    made = summarize((), (), Outcome.WON, 5, _metrics())
    assert (made.steps_t0, made.steps_t1, made.steps_t2, made.steps_t3) == (7, 3, 0, 1)
    assert made.proof_depth == 4
    plain = summarize((), (), Outcome.WON)
    assert plain.steps_t1 is None and plain.proof_depth is None


def test_old_summaries_without_the_fields_still_load() -> None:
    encoded = win().to_json()
    for name in ("steps_t0", "steps_t1", "steps_t2", "steps_t3", "proof_depth"):
        del encoded["summary"][name]
    assert GameRecord.from_json(encoded).summary.steps_t1 is None


@pytest.mark.parametrize("value", [-1, 1.5, "3"])
def test_proof_fields_must_be_counts(value: object) -> None:
    encoded = win().to_json()
    encoded["summary"]["steps_t2"] = value
    with pytest.raises(ValueError, match="steps_t2"):
        Summary.from_json(encoded["summary"])


def test_a_recorded_win_carries_its_board_proof(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.win()
    h.session.update()
    record = h.session.stats.last_record
    assert record is not None and isinstance(record.board, BoardRecord)
    assert (
        record.summary.steps_t0 is not None and record.summary.proof_depth is not None
    )


def test_a_win_is_told_its_expected_time(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    for _ in range(MIN_WINS):
        h.session.new_game()
        h.win()
        h.session.update()
        assert "expected" not in h.session.notice
    h.session.new_game()
    h.win()
    h.session.update()
    assert "; expected " in h.session.notice
    assert math.isfinite(h.session.stats.records.last_expected or math.nan)
