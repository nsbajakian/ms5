"""Expected time: how long a board should take you, from your own wins.

Each win's summary keeps its board's proof counts (steps per tier and
the proof's depth) beside its minimum clicks. For every mode, a ridge
least-squares fit of the log of your win times against those numbers
predicts the next board's time, from the wins before it only. Once a
mode has ``MIN_WINS`` such wins, a win is told how it compared ("expected
96.0 s, 12% faster"), and Statistics shows your *pace*: the mean of
time over expected across the last ``PACE_WINDOW`` wins (under 100% is
faster than your own history predicts).

The log keeps a slow board and a fast one in proportion, and the ridge
term (``RIDGE``, on every coefficient but the intercept) keeps the fit
steady with few wins. Features are scaled to similar sizes so one
penalty suits all of them.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Final

import numpy as np
import numpy.typing as npt

from .history import Summary

MIN_WINS: Final = 10
PACE_WINDOW: Final = 20
RIDGE: Final = 1.0
# Minimum clicks, T0 steps, T1 steps, T2 and T3 steps, proof depth.
SCALES: Final = (100.0, 100.0, 10.0, 1.0, 10.0)
SIZE: Final = len(SCALES) + 1


def features(summary: Summary) -> tuple[float, ...] | None:
    """Return a win's features for the fit.

    Args:
        summary: The win's summary.

    Returns:
        The intercept's 1, then the scaled minimum clicks, T0 steps, T1
        steps, T2 and T3 steps and proof depth; None when any is unknown
        (records from before they were kept).
    """
    values = (
        summary.min_clicks,
        summary.steps_t0,
        summary.steps_t1,
        None
        if summary.steps_t2 is None or summary.steps_t3 is None
        else summary.steps_t2 + summary.steps_t3,
        summary.proof_depth,
    )
    known = [value for value in values if value is not None]
    if len(known) != len(values):
        return None
    return (1.0, *(value / scale for value, scale in zip(known, SCALES, strict=True)))


@dataclass(slots=True)
class TimeFit:
    """A running least-squares fit of log win time, one mode's wins."""

    count: int = 0
    _xtx: npt.NDArray[np.float64] = field(
        default_factory=lambda: np.zeros((SIZE, SIZE))
    )
    _xty: npt.NDArray[np.float64] = field(default_factory=lambda: np.zeros(SIZE))

    def add(self, x: tuple[float, ...], seconds: float) -> None:
        """Take one win into the fit.

        Args:
            x: Its features.
            seconds: Its time; must be positive.
        """
        row = np.array(x)
        self._xtx += np.outer(row, row)
        self._xty += row * math.log(seconds)
        self.count += 1

    def predict(self, x: tuple[float, ...]) -> float | None:
        """Predict a board's time.

        Args:
            x: Its features.

        Returns:
            Seconds, or None before ``MIN_WINS`` wins.
        """
        if self.count < MIN_WINS:
            return None
        penalty = np.eye(SIZE) * RIDGE
        penalty[0, 0] = 0.0
        beta = np.linalg.solve(self._xtx + penalty, self._xty)
        return math.exp(float(np.array(x) @ beta))


@dataclass(slots=True)
class Pace:
    """One mode's fit and how its recent wins compared with it."""

    fit: TimeFit = field(default_factory=TimeFit)
    ratios: deque[float] = field(default_factory=lambda: deque(maxlen=PACE_WINDOW))
    last_expected: float | None = None

    def add(self, summary: Summary, seconds: float) -> float | None:
        """Compare a win with the wins before it, then learn from it.

        Args:
            summary: The win's summary.
            seconds: Its time.

        Returns:
            Its expected time, or None when unknown (too few earlier
            wins, or a win without the features).
        """
        x = features(summary)
        self.last_expected = None
        if x is None or seconds <= 0:
            return None
        expected = self.fit.predict(x)
        if expected is not None:
            self.ratios.append(seconds / expected)
        self.fit.add(x, seconds)
        self.last_expected = expected
        return expected

    @property
    def pace(self) -> float | None:
        """Return the mean of time over expected across recent wins.

        Returns:
            The ratio (1.0 is as expected), or None before any win had
            an expected time.
        """
        return sum(self.ratios) / len(self.ratios) if self.ratios else None


def describe_expected(seconds: float, expected: float) -> str:
    """Tell a win how it compared with its expected time.

    Args:
        seconds: The win's time.
        expected: The time the fit predicted.

    Returns:
        For example ``"expected 96.0 s, 12% faster"``.
    """
    change = seconds / expected - 1
    if abs(change) < 0.005:
        return f"expected {expected:.1f} s, right on it"
    word = "slower" if change > 0 else "faster"
    return f"expected {expected:.1f} s, {abs(change):.0%} {word}"
