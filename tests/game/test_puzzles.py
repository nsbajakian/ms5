"""Puzzles: making, grading and running them."""

from __future__ import annotations

import random
from collections.abc import Callable
from concurrent.futures import Executor, Future
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from board import Grid
from game import Outcome
from game import puzzles as puzzles_module
from game.positions import Deductions, Position
from game.practice_log import Attempt, PracticeLog, PuzzleKind
from game.puzzles import (
    QUIZ_SECONDS,
    Grade,
    Puzzle,
    PuzzleRunner,
    Stage,
    find_dealer,
    find_puzzle,
    find_puzzles,
    grade,
    quiz_dealer,
    quiz_from_position,
    quiz_puzzle,
)
from game.skills import RuleResult, SkillReport
from generator import (
    Difficulty,
    GeneratedBoard,
    GenerationFailed,
    GenerationRequest,
    GenerationStats,
    Generator,
    Level,
)
from solver import Oracle, Proof, Rule, Solver, Tier
from tests.fixtures import (
    COIN,
    COIN_CLICK,
    LINE,
    LINE_CLICK,
    ONE_TWO_ONE,
    ONE_TWO_ONE_CLICK,
)
from tests.game.test_replay import play
from tests.game.test_skills import record_of

OPENED = frozenset({3, 4, 5, 6, 7, 8})
POSITION = Position(ONE_TWO_ONE, OPENED)


def find() -> Puzzle:
    puzzle = find_puzzle(POSITION, "find:r:1", "Your game")
    assert puzzle is not None
    return puzzle


def quiz(**changes: Any) -> Puzzle:
    return replace(find(), kind=PuzzleKind.QUIZ, key="quiz:k", limit=30.0, **changes)


class Immediate(Executor):
    """Runs submitted work at once, on the calling thread."""

    def submit(
        self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any
    ) -> Future[Any]:
        future: Future[Any] = Future()
        try:
            future.set_result(fn(*args, **kwargs))
        except Exception as error:
            future.set_exception(error)
        return future


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


# Making puzzles.


def test_a_find_puzzle_asks_for_the_first_safe_deduction() -> None:
    puzzle = find()
    assert puzzle.kind is PuzzleKind.FIND
    assert puzzle.answers == {1}
    assert puzzle.required == {1}
    assert puzzle.rule is Rule.SUBSET
    assert puzzle.limit is None
    item = puzzle.explanation(1)
    assert item is not None and 1 in item.safe
    assert puzzle.explanation(7) is None


def test_no_find_puzzle_when_nothing_is_provably_safe() -> None:
    assert find_puzzle(Position(COIN, frozenset({COIN_CLICK})), "k", "t") is None


def test_grading_a_find_puzzle() -> None:
    puzzle = find()
    assert grade(puzzle, [1]) == Grade(frozenset({1}), frozenset(), frozenset())
    assert grade(puzzle, [0]) == Grade(frozenset(), frozenset({1}), frozenset({0}))
    assert grade(puzzle, [1]).correct
    assert not grade(puzzle, [0]).correct


def test_grading_a_quiz() -> None:
    puzzle = quiz(answers=frozenset({1, 2}))
    assert grade(puzzle, [1, 0]) == Grade(frozenset({1}), frozenset(), frozenset({0}))
    assert grade(puzzle, []) == Grade(frozenset(), frozenset({1}), frozenset())
    assert grade(puzzle, [2]).missed == {1}


def _missed_record(n: int = 0, **changes: Any) -> Any:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 0)
    record = record_of(game, outcome=Outcome.LOST, n=n)
    report = SkillReport({Rule.SUBSET: RuleResult(0, 1, 0.0)})
    return replace(record, analysis=report.to_json(), **changes)


def test_missed_chances_become_puzzles_newest_first() -> None:
    old, new = _missed_record(0), _missed_record(1)
    found = list(find_puzzles([old, new]))
    assert [p.key for p in found] == [f"find:{new.id}:1", f"find:{old.id}:1"]
    assert found[0].position == POSITION
    assert found[0].title.startswith("Your Beginner game of ")


def test_only_analyzed_full_records_with_misses_are_replayed() -> None:
    forced = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    clean = replace(
        record_of(forced),
        analysis=SkillReport({Rule.SUBSET: RuleResult(1, 0, 1.0)}).to_json(),
    )
    unanalyzed = replace(_missed_record(), analysis=None)
    pruned = _missed_record().pruned()
    assert list(find_puzzles([clean, unanalyzed, pruned])) == []


def test_solved_puzzles_are_skipped_and_canceling_stops() -> None:
    old, new = _missed_record(0), _missed_record(1)
    skip = frozenset({f"find:{new.id}:1"})
    assert [p.key for p in find_puzzles([old, new], skip)] == [f"find:{old.id}:1"]
    assert list(find_puzzles([old, new], canceled=lambda: True)) == []


def _generated(level: Level = Level.INTERMEDIATE, seed: int = 5) -> GeneratedBoard:
    from generator import PRESETS

    preset = PRESETS[level]
    request = GenerationRequest(
        preset.width, preset.height, preset.mines, 40, preset.difficulty, seed=seed
    )
    return Generator().generate(request)


def test_a_quiz_position_needs_the_level_s_top_tier() -> None:
    generated = _generated()
    puzzle = quiz_puzzle(generated, random.Random(1), "Intermediate quiz")
    assert puzzle.kind is PuzzleKind.QUIZ
    assert puzzle.limit == QUIZ_SECONDS
    assert puzzle.key.startswith("quiz:")
    assert puzzle.required <= puzzle.answers
    assert 1 <= len(puzzle.required) <= 8
    assert puzzle.rule in (Rule.SUBSET, Rule.OVERLAP)
    assert not puzzle.position.opened & generated.board.mines


def test_a_quiz_puzzle_keeps_its_tier_and_can_be_rebuilt() -> None:
    generated = _generated()
    puzzle = quiz_puzzle(generated, random.Random(1), "Intermediate quiz")
    assert puzzle.tier == generated.request.difficulty.max_tier
    assert puzzle.tier is not None
    again = quiz_from_position(puzzle.position, puzzle.tier, puzzle.key, puzzle.title)
    assert again is not None
    assert (again.required, again.answers, again.rule) == (
        puzzle.required,
        puzzle.answers,
        puzzle.rule,
    )
    assert find().tier is None
    assert quiz_from_position(POSITION, 0, "quiz:k", "q") is None


def test_without_a_good_position_the_quiz_settles_for_the_best(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(puzzles_module, "QUIZ_MAX_CELLS", 0)
    monkeypatch.setattr(puzzles_module, "QUIZ_TRIES", 40)
    puzzle = quiz_puzzle(_generated(), random.Random(2), "q")
    assert puzzle.required


def _line_board() -> GeneratedBoard:
    # The only step proves a mine, so no point proves a safe cell.
    oracle = Oracle(LINE)
    steps = Solver().solve(oracle.start(LINE_CLICK), oracle).steps
    request = GenerationRequest(4, 1, 1, LINE_CLICK, Difficulty(Tier.T0))
    return GeneratedBoard(
        request, LINE, Proof(LINE_CLICK, steps), (1,), GenerationStats(0, 0, 0, 0.0)
    )


def test_a_proof_without_safe_points_gives_no_quiz() -> None:
    with pytest.raises(ValueError):
        quiz_puzzle(_line_board(), random.Random(0), "q")
    empty = replace(_line_board(), proof=Proof(LINE_CLICK, ()))
    with pytest.raises(ValueError):
        quiz_puzzle(empty, random.Random(0), "q")


def test_the_quiz_dealer_deals_boards_of_its_level() -> None:
    seeds = iter(range(10))
    deal = quiz_dealer(Level.BEGINNER, seeds=lambda: next(seeds))
    puzzle = deal(lambda: False)
    assert puzzle is not None
    assert puzzle.title == "Beginner quiz"
    assert puzzle.position.grid == Grid(9, 9)
    assert puzzle.rule in (Rule.ZERO, Rule.FULL)


class Failing(Generator):
    def __init__(self, failures: int) -> None:
        super().__init__()
        self.failures = failures

    def generate(self, request: GenerationRequest) -> GeneratedBoard:
        if self.failures:
            self.failures -= 1
            raise GenerationFailed("no board")
        return super().generate(request)


def test_the_quiz_dealer_retries_and_gives_up() -> None:
    assert quiz_dealer(Level.BEGINNER, generator=Failing(1))(lambda: False)
    assert quiz_dealer(Level.BEGINNER, generator=Failing(3))(lambda: False) is None


def test_the_find_dealer_skips_solved_puzzles(tmp_path: Path) -> None:
    old, new = _missed_record(0), _missed_record(1)
    log = PracticeLog(tmp_path)
    solved = f"find:{new.id}:1"
    for key, found in ((solved, 1), (f"find:{old.id}:1", 0)):
        log.append(
            Attempt.new(
                kind=PuzzleKind.FIND,
                key=key,
                ended=0.0,
                seconds=1.0,
                position=POSITION,
                picked=[1],
                found=found,
                missed=1 - found,
                wrong=0,
            )
        )
    reads: list[int] = []

    def records() -> list[Any]:
        reads.append(1)
        return [old, new]

    deal = find_dealer(records, log)
    first = deal(lambda: False)
    assert first is not None and first.key == f"find:{old.id}:1"
    assert deal(lambda: False) is None
    assert reads == [1]


# Running puzzles.


def runner(
    tmp_path: Path,
    puzzles: list[Puzzle | None],
    kind: PuzzleKind = PuzzleKind.FIND,
    clock: Clock | None = None,
) -> PuzzleRunner:
    queue = list(puzzles)

    def deal(_canceled: Callable[[], bool]) -> Puzzle | None:
        return queue.pop(0)

    return PuzzleRunner(
        kind,
        deal,
        PracticeLog(tmp_path),
        executor=Immediate(),
        clock=clock or Clock(),
        wall=lambda: 5000.0,
    )


def test_a_find_puzzle_is_graded_at_the_first_pick(tmp_path: Path) -> None:
    run = runner(tmp_path, [find(), find()])
    assert run.stage is Stage.EMPTY
    assert run.next()
    assert run.stage is Stage.LOADING
    assert run.text() == puzzles_module.LOADING_TEXT[PuzzleKind.FIND]
    assert not run.next()
    assert run.poll()
    assert run.stage is Stage.SHOWING
    assert not run.poll()
    assert run.remaining() is None
    assert run.text().startswith("Your game. You guessed here")
    assert not run.pick(4)
    assert run.pick(1)
    assert run.stage is Stage.GRADED
    assert not run.pick(2)
    assert run.finish() is None
    assert run.text().splitlines()[0] == "Right: (2, 1) is provably safe."
    assert run.text().splitlines()[-1] == "Solved 1 of 1 this sitting."
    (logged,) = run.log.attempts()
    assert (logged.key, logged.picked, logged.found, logged.ended) == (
        "find:r:1",
        (1,),
        1,
        5000.0,
    )
    assert dict(logged.data) == {"rule": "Subset", "required": 1}
    run.next()
    run.poll()
    run.pick(0)
    assert run.text().splitlines()[0] == "(1, 1) cannot be proven safe here."
    item = run.explanation()
    assert item is not None and item.safe == {1}
    assert "Solved 1 of 2" in run.text()


def test_a_quiz_is_timed_and_toggles_picks(tmp_path: Path) -> None:
    clock = Clock()
    run = runner(tmp_path, [quiz(), quiz()], PuzzleKind.QUIZ, clock)
    run.next()
    run.poll()
    assert run.remaining() == 30.0
    assert run.pick(1) and run.pick(0) and run.pick(0)
    assert run.picked == {1}
    clock.now += 12.5
    assert run.remaining() == 17.5
    assert not run.poll()
    result = run.finish()
    assert result is not None and result.correct
    assert run.text().splitlines()[0] == "Found 1 of 1, in 12.5 s."
    run.next()
    run.poll()
    run.pick(0)
    clock.now += 31
    assert run.remaining() == 0
    assert run.poll()
    assert run.stage is Stage.GRADED
    assert run.seconds == 30.0
    assert run.text().splitlines()[0] == "Found 0 of 1, 1 not provable, in 30.0 s."
    assert run.remaining() is None


def test_a_quiz_counts_cells_beyond_its_level(tmp_path: Path) -> None:
    run = runner(tmp_path, [quiz(answers=frozenset({1, 2}))], PuzzleKind.QUIZ)
    run.next()
    run.poll()
    run.pick(1)
    run.pick(2)
    run.finish()
    assert run.text().splitlines()[0] == (
        "Found 1 of 1, 1 more beyond this level, in 0.0 s."
    )


def test_nothing_to_explain(tmp_path: Path) -> None:
    empty = quiz(required=frozenset(), proof=Deductions(frozenset(), frozenset(), ()))
    run = runner(tmp_path, [empty], PuzzleKind.QUIZ)
    assert run.explanation() is None
    run.next()
    run.poll()
    run.finish()
    assert run.explanation() is None
    assert run.text().splitlines()[0] == "Found 0 of 0, in 0.0 s."


def test_running_out_of_puzzles(tmp_path: Path) -> None:
    run = runner(tmp_path, [None])
    run.next()
    assert run.poll()
    assert run.stage is Stage.EMPTY
    assert run.text() == puzzles_module.EMPTY_TEXT[PuzzleKind.FIND]
    assert not run.pick(1)
    quiz_run = runner(tmp_path, [None], PuzzleKind.QUIZ)
    assert quiz_run.text() == puzzles_module.EMPTY_TEXT[PuzzleKind.QUIZ]


def test_a_failure_while_dealing_is_shown(tmp_path: Path) -> None:
    def deal(_canceled: Callable[[], bool]) -> Puzzle | None:
        raise GenerationFailed("no board")

    run = PuzzleRunner(
        PuzzleKind.QUIZ, deal, PracticeLog(tmp_path), executor=Immediate()
    )
    run.next()
    run.poll()
    assert run.stage is Stage.EMPTY
    assert run.text() == "Could not deal a puzzle: no board"


def test_an_attempt_that_cannot_be_saved_is_reported(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("")
    run = runner(blocker, [find()])
    run.log = PracticeLog(blocker / "practice")
    run.next()
    run.poll()
    run.pick(1)
    assert run.text().splitlines()[-1].startswith("The attempt could not be saved")


def test_a_closed_runner_deals_nothing(tmp_path: Path) -> None:
    run = PuzzleRunner(PuzzleKind.FIND, lambda _c: find(), PracticeLog(tmp_path))
    run.close()
    assert not run.next()


def test_the_default_executor_deals_on_a_thread(tmp_path: Path) -> None:
    run = PuzzleRunner(PuzzleKind.FIND, lambda _c: find(), PracticeLog(tmp_path))
    run.next()
    while not run.poll():
        pass
    assert run.stage is Stage.SHOWING
    run.close()


def test_a_quiz_attempt_logs_its_tier_and_a_find_attempt_does_not(
    tmp_path: Path,
) -> None:
    run = runner(tmp_path, [quiz(tier=2), find()], PuzzleKind.QUIZ)
    run.next()
    run.poll()
    run.finish()
    run.next()
    run.poll()
    run.pick(1)
    quiz_attempt, find_attempt = run.log.attempts()
    assert dict(quiz_attempt.data) == {"rule": "Subset", "required": 1, "tier": 2}
    assert dict(find_attempt.data) == {"rule": "Subset", "required": 1}


def test_an_empty_runner_can_explain_itself(tmp_path: Path) -> None:
    run = PuzzleRunner(
        None,
        lambda _canceled: None,
        PracticeLog(tmp_path),
        empty=lambda: "Come back later.",
        executor=Immediate(),
    )
    run.next()
    run.poll()
    assert run.text() == "Come back later."
