"""Probability training: dealing, grading, logging and calibration."""

from __future__ import annotations

import random
from collections.abc import Callable
from concurrent.futures import Executor, Future
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from board import Board, Grid
from game import estimation
from game.charts import ChartKind
from game.estimation import (
    CLOSE,
    NO_ESTIMATES,
    Estimate,
    EstimateGrade,
    EstimateRunner,
    LoggedEstimate,
    calibration_chart,
    calibration_summary,
    estimate_dealer,
    estimate_puzzle,
    fraction_text,
    logged_estimates,
)
from game.positions import Position
from game.practice_log import Attempt, PracticeLog, PuzzleKind
from game.puzzles import Stage
from generator import (
    Difficulty,
    GeneratedBoard,
    GenerationRequest,
    GenerationStats,
    Level,
)
from solver import (
    KnowledgeState,
    Oracle,
    ProbabilityEngine,
    ProbabilityResult,
    ProbabilityStatus,
    Proof,
    Solver,
    Tier,
)
from tests.fixtures import LINE, LINE_CLICK
from tests.game.test_puzzles import Clock, Failing, Immediate, _generated


def _board(board: Board, click: int) -> GeneratedBoard:
    # A board whose proof has no steps: only the first click is played.
    grid = board.grid
    request = GenerationRequest(
        grid.width, grid.height, board.mine_count, click, Difficulty(Tier.T0)
    )
    return GeneratedBoard(
        request, board, Proof(click, ()), (1,), GenerationStats(0, 0, 0, 0.0)
    )


# Two mines on a row of five; clicking the left end opens 0 and 1, which
# decide 2. One mine is left for 3 and 4, away from the open numbers.
TAIL = Board(Grid(5, 1), frozenset({2, 4}))


# Making puzzles.


def test_a_puzzle_asks_about_an_undecided_cell() -> None:
    generated = _generated()
    puzzle = estimate_puzzle(generated, random.Random(3), "Intermediate board")
    assert puzzle is not None
    assert 0 < puzzle.truth < 1
    assert puzzle.cell in puzzle.position.hidden
    assert puzzle.key == f"probability:{puzzle.position.key()}:{puzzle.cell}"
    odds = puzzle.odds.mine_probability
    assert odds[puzzle.cell] == puzzle.truth
    assert set(odds) == puzzle.position.hidden
    # Without the solver's narrowing the same chances come out, when the
    # engine may enumerate the whole frontier.
    plain = ProbabilityEngine(region_cap=10_000).analyze(puzzle.position.state())
    assert plain.mine_probability == odds
    # Decided cells are shown as certain.
    solved = Solver().solve(puzzle.position.state()).state
    assert all(odds[c] == 0 for c in solved.safe)
    assert all(odds[c] == 1 for c in solved.mines)


def test_the_cell_comes_from_beside_the_numbers_or_anywhere(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    generated = _generated()

    def near(puzzle: Estimate) -> bool:
        grid = puzzle.position.grid
        return bool(puzzle.position.opened.intersection(grid.neighbors(puzzle.cell)))

    monkeypatch.setattr(estimation, "FRONTIER_SHARE", 1.0)
    for seed in range(5):
        puzzle = estimate_puzzle(generated, random.Random(seed), "t")
        assert puzzle is not None and near(puzzle)
    monkeypatch.setattr(estimation, "FRONTIER_SHARE", 0.0)
    cells = set()
    for seed in range(20):
        puzzle = estimate_puzzle(generated, random.Random(seed), "t")
        assert puzzle is not None
        cells.add(near(puzzle))
    assert cells == {True, False}


def test_a_cell_away_from_the_numbers_when_none_beside_them_is_open() -> None:
    puzzle = estimate_puzzle(_board(TAIL, 0), random.Random(0), "t")
    assert puzzle is not None
    assert puzzle.cell in (3, 4)
    assert puzzle.truth == Fraction(1, 2)
    assert puzzle.odds.mine_probability[2] == 1


def test_no_puzzle_when_everything_is_decided_or_too_large() -> None:
    oracle = Oracle(LINE)
    assert len(oracle.start(LINE_CLICK).revealed) == 3
    assert estimate_puzzle(_board(LINE, LINE_CLICK), random.Random(0), "t") is None
    assert estimate_puzzle(_generated(), random.Random(0), "t", Unavailable()) is None


class Unavailable(ProbabilityEngine):
    """Finds every region too large to enumerate."""

    def analyze(self, state: KnowledgeState) -> ProbabilityResult:
        return ProbabilityResult(ProbabilityStatus.UNAVAILABLE)


def test_the_dealer_deals_boards_of_its_level() -> None:
    seeds = iter(range(10))
    deal = estimate_dealer(Level.BEGINNER, seeds=lambda: next(seeds))
    puzzle = deal(lambda: False)
    assert puzzle is not None
    assert puzzle.title == "Beginner board"
    assert puzzle.position.grid == Grid(9, 9)
    assert estimate_dealer(Level.BEGINNER, generator=Failing(3))(lambda: False) is None


# Grading.


def test_fractions_are_written_when_short() -> None:
    assert fraction_text(Fraction(3, 7)) == "3/7 (42.9%)"
    assert fraction_text(Fraction(1, 1000)) == "0.1%"


def test_the_error_is_in_percentage_points() -> None:
    near = EstimateGrade(40, Fraction(1, 2))
    assert near.error == 10.0 and near.close
    far = EstimateGrade(39, Fraction(1, 2))
    assert far.error == 11.0 and not far.close
    assert CLOSE == 10.0


# Running.


def _estimate(truth: Fraction = Fraction(1, 2)) -> Estimate:
    puzzle = estimate_puzzle(_board(TAIL, 0), random.Random(0), "Test board")
    assert puzzle is not None
    return Estimate(
        puzzle.key, puzzle.title, puzzle.position, puzzle.cell, truth, puzzle.odds
    )


def runner(
    path: Path, puzzles: list[Estimate | None], clock: Clock | None = None
) -> EstimateRunner:
    queue = list(puzzles)

    def deal(_canceled: Callable[[], bool]) -> Estimate | None:
        return queue.pop(0)

    return EstimateRunner(
        deal,
        PracticeLog(path),
        executor=Immediate(),
        clock=clock or Clock(),
        wall=lambda: 5000.0,
    )


def test_an_estimate_is_graded_and_logged(tmp_path: Path) -> None:
    clock = Clock()
    run = runner(tmp_path, [_estimate(), _estimate(Fraction(1, 5))], clock)
    assert run.text() == estimation.EMPTY_TEXT
    assert run.next()
    assert run.stage is Stage.LOADING
    assert run.text() == estimation.LOADING_TEXT
    assert not run.next()
    assert run.poll()
    assert not run.poll()
    assert run.stage is Stage.SHOWING
    assert run.estimate == 50
    puzzle = run.puzzle
    assert puzzle is not None and puzzle.cell == 4
    assert "cannot decide (5, 1) (outlined)" in run.text()
    assert run.set_estimate(140) and run.estimate == 100
    assert run.set_estimate(-5) and run.estimate == 0
    assert run.set_estimate(45)
    clock.now += 7.0
    result = run.finish()
    assert result == EstimateGrade(45, Fraction(1, 2))
    assert run.stage is Stage.GRADED
    assert not run.set_estimate(10)
    assert run.finish() is None
    lines = run.text().splitlines()
    assert lines[0] == (
        "The chance that (5, 1) is a mine is 1/2 (50.0%). "
        "You said 45%: off by 5.0 points. Close."
    )
    assert lines[1] == "Mean error this sitting: 5.0 points over 1 estimate."
    (attempt,) = run.log.attempts()
    assert attempt.kind is PuzzleKind.PROBABILITY
    assert attempt.picked == (4,)
    assert (attempt.found, attempt.missed, attempt.wrong) == (1, 0, 0)
    assert attempt.seconds == 7.0 and attempt.ended == 5000.0
    assert dict(attempt.data) == {
        "estimate": 45,
        "truth": 0.5,
        "exact": "1/2",
        "error": 5.0,
    }
    run.next()
    run.poll()
    run.set_estimate(80)
    run.finish()
    lines = run.text().splitlines()
    assert lines[0].endswith("off by 60.0 points. More than 10 points off.")
    assert lines[1] == "Mean error this sitting: 32.5 points over 2 estimates."
    last = list(run.log.attempts())[-1]
    assert (last.found, last.wrong) == (0, 1)


def test_running_out_and_failing(tmp_path: Path) -> None:
    run = runner(tmp_path, [None])
    run.next()
    run.poll()
    assert run.stage is Stage.EMPTY
    assert run.text() == estimation.EMPTY_TEXT
    assert run.finish() is None

    def deal(_canceled: Callable[[], bool]) -> Estimate | None:
        raise RuntimeError("no board")

    failing = EstimateRunner(deal, PracticeLog(tmp_path), executor=Immediate())
    failing.next()
    failing.poll()
    assert failing.text() == "Could not deal a puzzle: no board"


def test_an_attempt_that_cannot_be_saved_is_reported(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("")
    run = runner(blocker / "practice", [_estimate()])
    run.next()
    run.poll()
    run.finish()
    assert run.text().splitlines()[-1].startswith("The attempt could not be saved")


class Never(Executor):
    """Accepts work and never finishes it."""

    def submit(
        self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any
    ) -> Future[Any]:
        return Future()


def test_a_puzzle_still_being_dealt_is_waited_for(tmp_path: Path) -> None:
    run = EstimateRunner(lambda _c: None, PracticeLog(tmp_path), executor=Never())
    run.next()
    assert not run.poll()
    assert run.stage is Stage.LOADING


def test_the_default_executor_deals_on_a_thread(tmp_path: Path) -> None:
    run = EstimateRunner(lambda _c: _estimate(), PracticeLog(tmp_path))
    run.next()
    while not run.poll():
        pass
    assert run.stage is Stage.SHOWING
    run.close()
    assert not run.next()


# Calibration.


def _attempt(kind: PuzzleKind, data: dict[str, Any]) -> Attempt:
    position = Position(TAIL, frozenset({0, 1}))
    return Attempt.new(
        kind=kind,
        key="k",
        ended=1.0,
        seconds=1.0,
        position=position,
        picked=[3],
        found=1,
        missed=0,
        wrong=0,
        data=data,
    )


def test_only_well_formed_probability_attempts_are_read() -> None:
    good = {"estimate": 30, "truth": 0.25}
    attempts = [
        _attempt(PuzzleKind.PROBABILITY, good),
        _attempt(PuzzleKind.PROBABILITY, {"estimate": 100, "truth": 1}),
        _attempt(PuzzleKind.QUIZ, good),
        _attempt(PuzzleKind.PROBABILITY, {"estimate": True, "truth": 0.25}),
        _attempt(PuzzleKind.PROBABILITY, {"estimate": 30.0, "truth": 0.25}),
        _attempt(PuzzleKind.PROBABILITY, {"estimate": 30, "truth": False}),
        _attempt(PuzzleKind.PROBABILITY, {"estimate": 30, "truth": "1/4"}),
        _attempt(PuzzleKind.PROBABILITY, {"estimate": 101, "truth": 0.25}),
        _attempt(PuzzleKind.PROBABILITY, {"estimate": 30, "truth": 1.5}),
        _attempt(PuzzleKind.PROBABILITY, {}),
    ]
    assert logged_estimates(attempts) == [
        LoggedEstimate(30.0, 25.0),
        LoggedEstimate(100.0, 100.0),
    ]


def test_the_calibration_chart_plots_bands_against_the_diagonal() -> None:
    chart = calibration_chart(
        [
            LoggedEstimate(12.0, 10.0),
            LoggedEstimate(18.0, 30.0),
            LoggedEstimate(100.0, 80.0),
            LoggedEstimate(90.0, 100.0),
            LoggedEstimate(55.0, 50.0),
        ]
    )
    assert chart.kind is ChartKind.CALIBRATION
    assert chart.has_data
    yours, perfect = chart.series
    assert yours.points == ((15.0, 20.0), (55.0, 50.0), (95.0, 90.0))
    assert yours.dots and not yours.step
    assert perfect.points == ((0.0, 0.0), (100.0, 100.0))
    assert not perfect.dots
    assert chart.x_range == chart.y_range == (0.0, 100.0)
    empty = calibration_chart([])
    assert not empty.has_data and empty.series == ()
    assert empty.empty == NO_ESTIMATES


def test_the_summary_counts_the_estimates() -> None:
    assert calibration_summary([]) == NO_ESTIMATES
    assert calibration_summary([LoggedEstimate(30.0, 25.0)]) == (
        "1 estimate, a mean error of 5.0 points; 100% within 10 points."
    )
    assert calibration_summary(
        [LoggedEstimate(30.0, 25.0), LoggedEstimate(80.0, 50.0)]
    ) == ("2 estimates, a mean error of 17.5 points; 50% within 10 points.")
