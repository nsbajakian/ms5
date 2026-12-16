"""Generation benchmarks across levels and seeds."""

from __future__ import annotations

import statistics
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from generator import PRESETS, GenerationFailed, GenerationRequest, Generator, Level
from solver import Tier


@dataclass(frozen=True, slots=True)
class LevelReport:
    """Benchmark results for one level."""

    level: Level
    seeds: int
    failures: int
    p50_ms: float
    p95_ms: float
    max_ms: float
    mean_reseeds: float
    mean_repairs: float
    score_min: float
    score_p5: float
    score_median: float
    score_p95: float
    score_max: float
    median_depth: float
    mean_steps: dict[Tier, float]


def percentile(values: Sequence[float], q: float) -> float:
    """Return the nearest-rank percentile.

    Args:
        values: Samples.
        q: Percentile in [0, 100].

    Returns:
        The smallest sample with at least ``q`` percent of samples at or
        below it; 0.0 for no samples.
    """
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, -(-len(ordered) * q // 100))
    return ordered[int(rank) - 1]


def run_level(
    level: Level,
    seeds: Sequence[int],
    generator: Generator | None = None,
    clock: Callable[[], float] = time.perf_counter,
) -> LevelReport:
    """Generate one board per seed with the first click in the center.

    Args:
        level: Level to benchmark.
        seeds: Seeds to generate.
        generator: Generator to use; a default one if omitted.
        clock: Time source in seconds.

    Returns:
        Level report.
    """
    preset = PRESETS[level]
    generator = generator or Generator()
    click = (preset.height // 2) * preset.width + preset.width // 2
    times: list[float] = []
    reseeds: list[int] = []
    repairs: list[int] = []
    scores: list[float] = []
    depths: list[int] = []
    steps: dict[Tier, list[int]] = {tier: [] for tier in Tier}
    failures = 0
    for seed in seeds:
        request = GenerationRequest(
            preset.width,
            preset.height,
            preset.mines,
            click,
            preset.difficulty,
            seed=seed,
        )
        started = clock()
        try:
            result = generator.generate(request)
        except GenerationFailed:
            failures += 1
            continue
        finally:
            times.append((clock() - started) * 1000.0)
        metrics = result.metrics()
        reseeds.append(result.stats.reseeds)
        repairs.append(result.stats.repairs)
        scores.append(metrics.score)
        depths.append(metrics.proof_depth)
        for tier in Tier:
            steps[tier].append(metrics.steps_by_tier[tier])

    def mean(values: Sequence[float]) -> float:
        return statistics.fmean(values) if values else 0.0

    return LevelReport(
        level=level,
        seeds=len(seeds),
        failures=failures,
        p50_ms=percentile(times, 50),
        p95_ms=percentile(times, 95),
        max_ms=max(times, default=0.0),
        mean_reseeds=mean(reseeds),
        mean_repairs=mean(repairs),
        score_min=min(scores, default=0.0),
        score_p5=percentile(scores, 5),
        score_median=statistics.median(scores) if scores else 0.0,
        score_p95=percentile(scores, 95),
        score_max=max(scores, default=0.0),
        median_depth=statistics.median(depths) if depths else 0.0,
        mean_steps={tier: mean(values) for tier, values in steps.items()},
    )


def render_markdown(reports: Sequence[LevelReport]) -> str:
    """Render reports as Markdown tables.

    Args:
        reports: One report per level.

    Returns:
        Markdown text.
    """
    lines = [
        "| Level | Seeds | Fail | p50 ms | p95 ms | Max ms | Reseeds | Repairs |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in reports:
        lines.append(
            f"| {r.level.value} | {r.seeds} | {r.failures} | {r.p50_ms:.0f} "
            f"| {r.p95_ms:.0f} | {r.max_ms:.0f} | {r.mean_reseeds:.2f} "
            f"| {r.mean_repairs:.1f} |"
        )
    lines += [
        "",
        "| Level | Score min | Score p5 | Score median | Score p95 | Score max "
        "| Depth median | T0 | T1 | T2 | T3 |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in reports:
        steps = " | ".join(f"{r.mean_steps[t]:.1f}" for t in Tier)
        lines.append(
            f"| {r.level.value} | {r.score_min:.1f} | {r.score_p5:.1f} "
            f"| {r.score_median:.1f} | {r.score_p95:.1f} | {r.score_max:.1f} "
            f"| {r.median_depth:.0f} | {steps} |"
        )
    return "\n".join(lines) + "\n"
