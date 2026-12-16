from __future__ import annotations

from itertools import count

from analytics import percentile, render_markdown, run_level
from generator import Generator, Level
from solver import Tier


def test_percentile() -> None:
    assert percentile([], 50) == 0.0
    assert percentile([3.0, 1.0, 2.0], 50) == 2.0
    assert percentile([1.0, 2.0, 3.0, 4.0], 95) == 4.0
    assert percentile([5.0], 0) == 5.0


def test_run_level_and_render() -> None:
    ticks = count()
    report = run_level(Level.BEGINNER, [0, 1, 2], clock=lambda: float(next(ticks)))
    assert report.seeds == 3
    assert report.failures == 0
    assert report.p50_ms == 1000.0
    assert report.mean_steps[Tier.T1] == 0.0
    assert (
        report.score_min
        <= report.score_p5
        <= report.score_median
        <= report.score_p95
        <= report.score_max
    )
    text = render_markdown([report])
    assert "| beginner | 3 | 0 | 1000 |" in text
    assert text.endswith("|\n")


def test_failures_are_counted() -> None:
    report = run_level(
        Level.ADVANCED, [0], generator=Generator(max_reseeds=0, repair_factor=0)
    )
    assert report.failures == 1
    assert report.score_median == 0.0
    assert report.mean_reseeds == 0.0
