"""Chart data: win rate, times, streaks, missed deductions and splits.

Everything here is derived from the history's records and holds no
drawing code; ``ui/charts_window.py`` only draws the ``Chart`` values.

Which games count follows the statistics: those of one mode (``Mode.key``)
that used no assist. Abandoned games count as played, and break a
streak. The x axis is the game's number among those games, so a range
such as "last 20" keeps the numbers of the full run. Records that were
pruned still have their outcome, time and analysis, so they appear in
every chart except the split times, which need the moves.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from solver import Rule

from .bests import progress_curve, split_times
from .history import GameRecord, Outcome
from .rating import PAR, rating_lines
from .skills import RULE_ORDER, mode_label, report_of

WINDOW: Final = 20
MAX_RULES: Final = 5
TICK_TARGET: Final = 5
# The rating chart's y axis spans at least this many points.
RATING_SPAN: Final = 100.0
# A rating line with more points than this is drawn without dots.
DOT_LIMIT: Final = 40
SPLIT_LABELS: Final = ("25%", "50%", "75%")
# The ranges offered: a label and the number of newest games, None for all.
RANGES: Final = (("All games", None), ("Last 100", 100), ("Last 20", 20))

Point = tuple[float, float]


class ChartKind(StrEnum):
    """The charts, in the order they are shown."""

    WIN_RATE = "win rate"
    TIMES = "times"
    STREAKS = "streaks"
    RULES = "rule misses"
    SPLITS = "splits"
    CALIBRATION = "calibration"
    RATINGS = "ratings"


# The charts of one mode's games; calibration is drawn from the practice
# log, and the ratings from the games of every mode.
HISTORY_CHARTS: Final = (
    ChartKind.WIN_RATE,
    ChartKind.TIMES,
    ChartKind.STREAKS,
    ChartKind.RULES,
    ChartKind.SPLITS,
)


@dataclass(frozen=True, slots=True)
class Series:
    """One line of a chart: points in x order, drawn as steps or not.

    ``dots`` marks each point (a step line never has them).
    """

    label: str
    points: tuple[Point, ...]
    step: bool = False
    dots: bool = True


@dataclass(frozen=True, slots=True)
class Chart:
    """A chart ready to draw.

    ``empty`` is the message to show instead when no series has a point.
    """

    kind: ChartKind
    title: str
    y_label: str
    series: tuple[Series, ...]
    x_range: tuple[float, float]
    y_range: tuple[float, float]
    x_ticks: tuple[float, ...]
    y_ticks: tuple[float, ...]
    empty: str

    @property
    def has_data(self) -> bool:
        """Report whether anything can be drawn.

        Returns:
            True when some series has a point.
        """
        return any(s.points for s in self.series)


@dataclass(frozen=True, slots=True)
class ModeChoice:
    """A mode the history has games of."""

    key: str
    label: str


def mode_choices(records: Iterable[GameRecord]) -> list[ModeChoice]:
    """List the modes that have games, in order of first appearance.

    Args:
        records: History records.

    Returns:
        One choice per mode key.
    """
    found: dict[str, str] = {}
    for record in records:
        found.setdefault(record.mode.key, mode_label(record))
    return [ModeChoice(key, label) for key, label in found.items()]


def counted(records: Iterable[GameRecord], mode_key: str) -> list[GameRecord]:
    """Pick the games of a mode that count, oldest first.

    Args:
        records: History records, oldest first.
        mode_key: ``Mode.key``.

    Returns:
        Unassisted games of the mode, of any outcome.
    """
    return [r for r in records if r.mode.key == mode_key and not r.assisted]


def nice_ticks(low: float, high: float, *, integer: bool = False) -> tuple[float, ...]:
    """Choose round tick values within a range.

    Args:
        low: Start of the range.
        high: End of the range, above ``low``.
        integer: Keep the step at 1 or more, for counts.

    Returns:
        About ``TICK_TARGET`` ticks, multiples of 1, 2 or 5 powers of ten.
    """
    step = _step(high - low, integer)
    first = math.ceil(low / step - 1e-9)
    last = math.floor(high / step + 1e-9)
    return tuple(round(i * step, 10) for i in range(first, last + 1))


def _step(span: float, integer: bool) -> float:
    raw = span / TICK_TARGET
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= raw - 1e-12)
    return max(step, 1.0) if integer else step


def _x_axis(first: int, last: int) -> tuple[tuple[float, float], tuple[float, ...]]:
    if first >= last:
        return (first - 0.5, last + 0.5), (float(first),)
    return (float(first), float(last)), nice_ticks(first, last, integer=True)


def _y_axis(
    low: float, high: float, *, integer: bool = False
) -> tuple[tuple[float, float], tuple[float, ...]]:
    """Return a y range that reaches the ticks above and below the data."""
    if high <= low:
        high = low + 1
    step = _step(high - low, integer)
    bottom = math.floor(low / step + 1e-9) * step
    top = math.ceil(high / step - 1e-9) * step
    return (bottom, top), nice_ticks(bottom, top, integer=integer)


def _clip(points: Sequence[Point], first: int) -> tuple[Point, ...]:
    return tuple(p for p in points if p[0] >= first)


def _win_rate(games: Sequence[GameRecord]) -> list[Series]:
    wins = [g.outcome is Outcome.WON for g in games]
    points = []
    for i in range(len(games)):
        window = wins[max(0, i - WINDOW + 1) : i + 1]
        points.append((i + 1.0, 100.0 * sum(window) / len(window)))
    return [Series(f"Win rate, last {WINDOW} games (%)", tuple(points))]


def _times(games: Sequence[GameRecord]) -> list[Series]:
    times: list[Point] = []
    best: list[Point] = []
    record: float | None = None
    for i, game in enumerate(games, start=1):
        if game.outcome is Outcome.WON:
            times.append((float(i), game.seconds))
            record = game.seconds if record is None else min(record, game.seconds)
            best.append((float(i), record))
    return [Series("Time (s)", tuple(times)), Series("Best so far", tuple(best), True)]


def _streaks(games: Sequence[GameRecord]) -> list[Series]:
    wins: list[Point] = []
    others: list[Point] = []
    won = lost = 0
    for i, game in enumerate(games, start=1):
        if game.outcome is Outcome.WON:
            won, lost = won + 1, 0
        else:
            won, lost = 0, lost + 1
        wins.append((float(i), float(won)))
        others.append((float(i), float(-lost)))
    return [
        Series("Win streak", tuple(wins)),
        Series("Games without a win", tuple(others)),
    ]


def _rule_misses(games: Sequence[GameRecord]) -> list[Series]:
    reports = [
        (i, report)
        for i, g in enumerate(games, start=1)
        if (report := report_of(g)) is not None
    ]
    missed: dict[Rule, int] = {}
    for _, report in reports:
        for rule, result in report.rules.items():
            missed[rule] = missed.get(rule, 0) + result.missed
    worst = sorted(
        (rule for rule, n in missed.items() if n),
        key=lambda rule: (-missed[rule], RULE_ORDER[rule]),
    )[:MAX_RULES]
    series = []
    for rule in worst:
        points = []
        for j, (i, _) in enumerate(reports):
            window = [r for _, r in reports[max(0, j - WINDOW + 1) : j + 1]]
            results = [r.rules[rule] for r in window if rule in r.rules]
            chances = sum(r.found + r.missed for r in results)
            if chances:
                points.append(
                    (float(i), 100.0 * sum(r.missed for r in results) / chances)
                )
        series.append(Series(rule.value, tuple(points)))
    return series


def _splits(games: Sequence[GameRecord]) -> list[Series]:
    points: list[list[Point]] = [[] for _ in SPLIT_LABELS]
    for i, game in enumerate(games, start=1):
        if game.outcome is Outcome.WON:
            for line, split in zip(
                points, split_times(progress_curve(game)), strict=True
            ):
                if split is not None:
                    line.append((float(i), split))
    return [
        Series(label, tuple(p)) for label, p in zip(SPLIT_LABELS, points, strict=True)
    ]


_BUILDERS: Final[
    dict[
        ChartKind, tuple[Callable[[Sequence[GameRecord]], list[Series]], str, str, str]
    ]
] = {
    ChartKind.WIN_RATE: (_win_rate, "Win rate", "% won", "No games yet."),
    ChartKind.TIMES: (_times, "Times of won games", "seconds", "No won games yet."),
    ChartKind.STREAKS: (_streaks, "Streaks", "games", "No games yet."),
    ChartKind.RULES: (
        _rule_misses,
        "Missed deductions by rule",
        "% missed",
        "No missed deductions, or no analyzed games yet.",
    ),
    ChartKind.SPLITS: (
        _splits,
        "Split times of won games",
        "seconds",
        "No won games with moves yet.",
    ),
}


def build_chart(
    kind: ChartKind, games: Sequence[GameRecord], limit: int | None = None
) -> Chart:
    """Work out one chart.

    Args:
        kind: Which chart, one of ``HISTORY_CHARTS``.
        games: Counted games of one mode, oldest first (see ``counted``).
        limit: Show only this many newest games; None for all.

    Returns:
        The chart; with no games its series are empty.
    """
    build, title, y_label, empty = _BUILDERS[kind]
    last = len(games)
    first = 1 if limit is None else max(1, last - limit + 1)
    series = tuple(
        Series(s.label, _clip(s.points, first), s.step) for s in build(games)
    )
    values = [y for s in series for _, y in s.points]
    x_range, x_ticks = _x_axis(first, max(first, last))
    y_range: tuple[float, float]
    y_ticks: tuple[float, ...]
    if kind in (ChartKind.WIN_RATE, ChartKind.RULES):
        y_range, y_ticks = (0.0, 100.0), (0.0, 25.0, 50.0, 75.0, 100.0)
    else:
        low = min(values, default=0.0)
        high = max(values, default=1.0)
        y_range, y_ticks = _y_axis(
            min(low, 0.0), high, integer=kind is ChartKind.STREAKS
        )
    return Chart(
        kind, title, y_label, series, x_range, y_range, x_ticks, y_ticks, empty
    )


def build_charts(
    records: Iterable[GameRecord], mode_key: str, limit: int | None = None
) -> tuple[Chart, ...]:
    """Work out every chart of a mode.

    Args:
        records: History records, oldest first.
        mode_key: ``Mode.key``.
        limit: Show only this many newest games; None for all.

    Returns:
        One chart per kind in ``HISTORY_CHARTS``, in order.
    """
    games = counted(records, mode_key)
    return tuple(build_chart(kind, games, limit) for kind in HISTORY_CHARTS)


def rating_chart(records: Iterable[GameRecord], limit: int | None = None) -> Chart:
    """Work out the chart of each rule's rating (``game.rating``).

    Args:
        records: History records of every mode, oldest first.
        limit: Show only this many newest counted games; None for all.

    Returns:
        The chart: one line per rated rule, over the counted games
        (unassisted, with a skill report). With none, its series are
        empty.
    """
    count, lines = rating_lines(records)
    first = 1 if limit is None else max(1, count - limit + 1)
    series = tuple(
        Series(rule.value, clipped, dots=len(clipped) <= DOT_LIMIT)
        for rule, points in lines.items()
        if (clipped := _clip(points, first))
    )
    values = [y for s in series for _, y in s.points]
    low = min(values, default=PAR)
    high = max(values, default=PAR)
    if high - low < RATING_SPAN:
        middle = (low + high) / 2
        low, high = middle - RATING_SPAN / 2, middle + RATING_SPAN / 2
    x_range, x_ticks = _x_axis(first, max(first, count))
    y_range, y_ticks = _y_axis(low, high)
    return Chart(
        ChartKind.RATINGS,
        "Skill rating by rule",
        "rating",
        series,
        x_range,
        y_range,
        x_ticks,
        y_ticks,
        "No analyzed games yet. Ratings follow the deductions of unassisted games.",
    )
