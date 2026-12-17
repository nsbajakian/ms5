"""Probability training: estimate a cell's mine chance, then see the truth.

A puzzle (``Estimate``) is a position from a fresh board of a level, at a
random point of its proof, and one hidden cell that the open numbers
cannot decide. The player sets an estimate of its mine chance in whole
percent; the answer is the exact probability over every layout that fits
the open numbers and the mine count (``ProbabilityEngine``). The score is
the error in percentage points; an estimate within ``CLOSE`` points
counts as correct in the practice log.

Each attempt is logged as ``PuzzleKind.PROBABILITY`` with the estimate,
the truth and the error in its data. The calibration chart folds those
attempts: estimates are put in bands of ``BAND`` points, and each band
is drawn at its mean estimate against the mean true chance, beside the
diagonal of perfect calibration.

``EstimateRunner`` deals on a background thread, grades and logs, like
``PuzzleRunner`` does for the other puzzles.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Iterable
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from fractions import Fraction
from types import MappingProxyType
from typing import Final

from analysis import cell_name
from generator import PRESETS, GeneratedBoard, Generator, Level
from solver import ProbabilityEngine, ProbabilityResult, ProbabilityStatus, Solver

from .charts import Chart, ChartKind, Series
from .positions import Position, position_at_step
from .practice_log import Attempt, PracticeLog, PuzzleKind
from .puzzles import Canceled, Stage, fresh_board

# An estimate within this many percentage points counts as correct.
CLOSE: Final = 10.0
# Proof points tried on one board for an undecided cell.
TRIES: Final = 12
# How often the cell is taken from beside the open numbers, when it can be.
FRONTIER_SHARE: Final = 0.75
# Width of a calibration band, in percentage points.
BAND: Final = 10
# A fraction is shown as such only when its denominator is this or less.
MAX_DENOMINATOR: Final = 999
START_ESTIMATE: Final = 50
TICKS: Final = (0.0, 25.0, 50.0, 75.0, 100.0)
EMPTY_TEXT: Final = "No board could be generated. Press Next to try again."
LOADING_TEXT: Final = "Dealing a board…"
NO_ESTIMATES: Final = (
    "No estimates yet. Each one you make in Probability training shows up here."
)


@dataclass(frozen=True, slots=True)
class Estimate:
    """A position and the undecided cell whose mine chance is asked for.

    ``truth`` is the cell's exact mine probability, strictly between 0
    and 1. ``odds`` holds every hidden cell's, the decided ones as 0 or
    1, to show once the estimate is graded.
    """

    key: str
    title: str
    position: Position
    cell: int
    truth: Fraction
    odds: ProbabilityResult


@dataclass(frozen=True, slots=True)
class EstimateGrade:
    """An estimate in whole percent and the truth it is judged against."""

    estimate: int
    truth: Fraction

    @property
    def error(self) -> float:
        """Return how far off the estimate was.

        Returns:
            The absolute error in percentage points.
        """
        return abs(self.estimate - 100 * float(self.truth))

    @property
    def close(self) -> bool:
        """Report whether the estimate counts as correct.

        Returns:
            True when the error is at most ``CLOSE`` points.
        """
        return self.error <= CLOSE


type EstimateDealer = Callable[[Canceled], Estimate | None]


def estimate_puzzle(
    generated: GeneratedBoard,
    rng: random.Random,
    title: str,
    engine: ProbabilityEngine | None = None,
) -> Estimate | None:
    """Pick a position and an undecided cell from a generated board.

    Up to ``TRIES`` points of the proof are tried in random order; the
    first with an undecided cell and exact probabilities is used. The
    probabilities are worked out after the solver has decided every cell
    it can, which keeps the enumerated regions small. The
    cell comes from beside the open numbers ``FRONTIER_SHARE`` of the
    time when there is one there, and otherwise from all undecided cells.

    Args:
        generated: A board with its proof.
        rng: Chooses the point and the cell.
        title: What to call the puzzle.
        engine: Computes the probabilities; a new one if omitted.

    Returns:
        The puzzle, or None when no point tried has an undecided cell.
    """
    engine = engine or ProbabilityEngine()
    points = list(range(len(generated.proof.steps) + 1))
    rng.shuffle(points)
    for point in points[:TRIES]:
        position = position_at_step(generated, point)
        # Deciding what can be decided first keeps the regions small.
        known = Solver().solve(position.state()).state
        result = engine.analyze(known)
        if result.status is not ProbabilityStatus.EXACT:
            continue
        chances = result.mine_probability
        open_cells = sorted(c for c, p in chances.items() if 0 < p < 1)
        if not open_cells:
            continue
        grid = position.grid
        frontier = [
            c for c in open_cells if position.opened.intersection(grid.neighbors(c))
        ]
        pool = frontier if frontier and rng.random() < FRONTIER_SHARE else open_cells
        cell = rng.choice(pool)
        key = f"probability:{position.key()}:{cell}"
        every = {c: Fraction(0) for c in known.safe}
        every.update({c: Fraction(1) for c in known.mines})
        every.update(chances)
        odds = replace(result, mine_probability=MappingProxyType(every))
        return Estimate(key, title, position, cell, chances[cell], odds)
    return None


def estimate_dealer(
    level: Level,
    seeds: Callable[[], int] = time.time_ns,
    generator: Generator | None = None,
) -> EstimateDealer:
    """Deal probability puzzles from fresh boards of a level.

    Args:
        level: The level whose boards are used.
        seeds: Seeds for the boards.
        generator: Generator to use; a sequential one if omitted.

    Returns:
        A dealer; it gives None when no board could be generated or the
        board had no undecided cell.
    """
    making = generator or Generator()
    engine = ProbabilityEngine()
    title = f"{level.value.capitalize()} board"

    def deal(_canceled: Canceled) -> Estimate | None:
        fresh = fresh_board(PRESETS[level], seeds, making)
        return None if fresh is None else estimate_puzzle(*fresh, title, engine)

    return deal


def fraction_text(value: Fraction) -> str:
    """Write a probability as a fraction and a percentage.

    Args:
        value: The probability.

    Returns:
        ``"3/7 (42.9%)"``, or only the percentage when the fraction is
        too long to read.
    """
    percent = f"{100 * float(value):.1f}%"
    if value.denominator > MAX_DENOMINATOR:
        return percent
    return f"{value.numerator}/{value.denominator} ({percent})"


class EstimateRunner:
    """Deal probability puzzles, grade the estimates and log the attempts.

    Dealing runs on ``executor``; ``poll`` picks the result up. ``clock``
    is monotonic seconds for timing and ``wall`` the epoch time stored in
    the log.
    """

    def __init__(
        self,
        deal: EstimateDealer,
        log: PracticeLog,
        *,
        executor: Executor | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
    ) -> None:
        """Prepare a runner; call ``next`` to deal the first puzzle.

        Args:
            deal: Makes the next puzzle, or None when it cannot.
            log: Where attempts are written.
            executor: Runs the dealing; one thread if omitted.
            clock: Monotonic time in seconds.
            wall: Epoch time in seconds.
        """
        self._deal = deal
        self.log = log
        self._executor = executor or ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="estimates"
        )
        self._clock = clock
        self._wall = wall
        self._pending: Future[Estimate | None] | None = None
        self._canceled = False
        self._started = 0.0
        self.stage = Stage.EMPTY
        self.puzzle: Estimate | None = None
        self.estimate = START_ESTIMATE
        self.result: EstimateGrade | None = None
        self.errors: list[float] = []
        self.error = ""

    def next(self) -> bool:
        """Deal the next puzzle, unless one is being dealt.

        Returns:
            True when dealing started.
        """
        if self.stage is Stage.LOADING or self._canceled:
            return False
        self.stage = Stage.LOADING
        self.puzzle, self.result = None, None
        self._pending = self._executor.submit(self._deal, lambda: self._canceled)
        return True

    def poll(self) -> bool:
        """Pick up a dealt puzzle.

        Returns:
            True when the stage changed.
        """
        pending = self._pending
        if pending is None or not pending.done():
            return False
        self._pending = None
        try:
            puzzle = pending.result()
        except Exception as error:  # shown to the player, not raised
            self.error = f"Could not deal a puzzle: {error}"
            puzzle = None
        self.puzzle = puzzle
        self.stage = Stage.EMPTY if puzzle is None else Stage.SHOWING
        self.estimate = START_ESTIMATE
        self._started = self._clock()
        return True

    def set_estimate(self, percent: int) -> bool:
        """Set the estimate while a puzzle is shown.

        Args:
            percent: The mine chance in whole percent; kept within 0 to 100.

        Returns:
            True when the estimate could be changed.
        """
        if self.stage is not Stage.SHOWING:
            return False
        self.estimate = min(100, max(0, percent))
        return True

    def finish(self) -> EstimateGrade | None:
        """Grade the estimate and log the attempt.

        Returns:
            The grade, or None when no puzzle is being shown.
        """
        puzzle = self.puzzle
        if self.stage is not Stage.SHOWING or puzzle is None:
            return None
        result = EstimateGrade(self.estimate, puzzle.truth)
        self.result, self.stage = result, Stage.GRADED
        self.errors.append(result.error)
        truth = puzzle.truth
        attempt = Attempt.new(
            kind=PuzzleKind.PROBABILITY,
            key=puzzle.key,
            ended=self._wall(),
            seconds=self._clock() - self._started,
            position=puzzle.position,
            picked=[puzzle.cell],
            found=int(result.close),
            missed=0,
            wrong=int(not result.close),
            data={
                "estimate": result.estimate,
                "truth": float(truth),
                "exact": f"{truth.numerator}/{truth.denominator}",
                "error": result.error,
            },
        )
        try:
            self.log.append(attempt)
        except OSError as error:
            self.error = f"The attempt could not be saved: {error}"
        return result

    def text(self) -> str:
        """Describe the current stage for the window's panel.

        Returns:
            Plain text.
        """
        if self.stage is Stage.LOADING:
            return LOADING_TEXT
        puzzle = self.puzzle
        if self.stage is Stage.EMPTY or puzzle is None:
            return self.error or EMPTY_TEXT
        name = cell_name(puzzle.position.grid, puzzle.cell)
        if self.stage is Stage.SHOWING:
            return (
                f"{puzzle.title}. The open numbers cannot decide {name} (outlined). "
                "Set your estimate of its mine chance, then press Done."
            )
        result = self.result
        assert result is not None
        verdict = "Close." if result.close else f"More than {CLOSE:g} points off."
        count = len(self.errors)
        mean = sum(self.errors) / count
        noun = "estimate" if count == 1 else "estimates"
        lines = [
            f"The chance that {name} is a mine is {fraction_text(result.truth)}. "
            f"You said {result.estimate}%: off by {result.error:.1f} points. "
            f"{verdict}",
            f"Mean error this sitting: {mean:.1f} points over {count} {noun}.",
        ]
        if self.error:
            lines.append(self.error)
        return "\n".join(lines)

    def close(self) -> None:
        """Stop dealing; a puzzle being dealt is dropped."""
        self._canceled = True
        self._executor.shutdown(wait=False, cancel_futures=True)


@dataclass(frozen=True, slots=True)
class LoggedEstimate:
    """An estimate read back from the log, both values in percent."""

    estimate: float
    truth: float


def logged_estimates(attempts: Iterable[Attempt]) -> list[LoggedEstimate]:
    """Read the probability attempts' estimates and truths.

    Args:
        attempts: Every attempt, oldest first.

    Returns:
        One entry per probability attempt whose data is well formed,
        oldest first.
    """
    found = []
    for attempt in attempts:
        if attempt.kind is not PuzzleKind.PROBABILITY:
            continue
        estimate = attempt.data.get("estimate")
        truth = attempt.data.get("truth")
        if not isinstance(estimate, int) or isinstance(estimate, bool):
            continue
        if not isinstance(truth, int | float) or isinstance(truth, bool):
            continue
        if 0 <= estimate <= 100 and 0 <= truth <= 1:
            found.append(LoggedEstimate(float(estimate), 100.0 * truth))
    return found


def calibration_chart(estimates: Iterable[LoggedEstimate]) -> Chart:
    """Work out the calibration chart.

    Args:
        estimates: Logged estimates.

    Returns:
        A chart with one point per band of estimates (the band's mean
        estimate against its mean truth) and the diagonal of perfect
        calibration; with no estimates its series are empty.
    """
    bands: dict[int, list[LoggedEstimate]] = {}
    for item in estimates:
        band = min(int(item.estimate) // BAND, 100 // BAND - 1)
        bands.setdefault(band, []).append(item)
    points = tuple(
        (
            sum(i.estimate for i in group) / len(group),
            sum(i.truth for i in group) / len(group),
        )
        for _, group in sorted(bands.items())
    )
    series: tuple[Series, ...] = ()
    if points:
        series = (
            Series("Your estimates", points),
            Series("Perfect calibration", ((0.0, 0.0), (100.0, 100.0)), dots=False),
        )
    return Chart(
        ChartKind.CALIBRATION,
        "Your estimates (across) against the true chance",
        "% true chance",
        series,
        (0.0, 100.0),
        (0.0, 100.0),
        TICKS,
        TICKS,
        NO_ESTIMATES,
    )


def calibration_summary(estimates: Iterable[LoggedEstimate]) -> str:
    """Sum up every logged estimate.

    Args:
        estimates: Logged estimates.

    Returns:
        The count, the mean error and the share within ``CLOSE`` points,
        or that there are none yet.
    """
    errors = [abs(i.estimate - i.truth) for i in estimates]
    if not errors:
        return NO_ESTIMATES
    count = len(errors)
    mean = sum(errors) / count
    close = 100 * sum(e <= CLOSE for e in errors) / count
    noun = "estimate" if count == 1 else "estimates"
    return (
        f"{count} {noun}, a mean error of {mean:.1f} points; "
        f"{close:.0f}% within {CLOSE:g} points."
    )
