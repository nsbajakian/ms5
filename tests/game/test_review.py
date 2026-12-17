"""The review schedule, rebuilding puzzles from attempts, and the dealer."""

from __future__ import annotations

import random
from dataclasses import replace
from pathlib import Path
from typing import Any

from game.positions import Position
from game.practice_log import Attempt, PracticeLog, PuzzleKind
from game.puzzles import QUIZ_SECONDS, Stage, quiz_puzzle
from game.review import (
    DAY,
    INTERVAL_DAYS,
    ReviewItem,
    due_count,
    empty_text,
    rebuild,
    review_dealer,
    review_runner,
    schedule,
)
from tests.fixtures import ONE_TWO_ONE
from tests.game.test_puzzles import Immediate, _generated

POSITION = Position(ONE_TWO_ONE, frozenset({3, 4, 5, 6, 7, 8}))
NEVER = lambda: False  # noqa: E731


def attempt(
    key: str = "find:a", ended: float = 0.0, correct: bool = False, **changes: Any
) -> Attempt:
    values: dict[str, Any] = {
        "kind": PuzzleKind.FIND,
        "key": key,
        "ended": ended,
        "seconds": 1.0,
        "position": POSITION,
        "picked": [1],
        "found": 1 if correct else 0,
        "missed": 0 if correct else 1,
        "wrong": 0,
    }
    values.update(changes)
    return Attempt.new(**values)


def only(attempts: list[Attempt], now: float = 0.0) -> ReviewItem:
    (item,) = schedule(attempts, now)
    return item


# The schedule.


def test_keys_answered_correctly_only_are_not_reviewed() -> None:
    assert schedule([], 0.0) == []
    assert schedule([attempt(correct=True), attempt(ended=1, correct=True)], 9.0) == []


def test_a_wrong_attempt_goes_to_box_one_and_falls_due_a_day_later() -> None:
    item = only([attempt(ended=1000.0)])
    assert (item.box, item.due, item.key, item.kind) == (
        1,
        1000.0 + DAY,
        "find:a",
        PuzzleKind.FIND,
    )
    assert not item.is_due(1000.0 + DAY - 1)
    assert item.is_due(1000.0 + DAY)


def test_correct_answers_climb_the_boxes_and_the_top_box_is_learned() -> None:
    attempts = [attempt(ended=0.0)]
    for box in range(2, 6):
        attempts.append(attempt(ended=float(box), correct=True))
        item = only(attempts)
        assert item.box == box
        assert item.due == box + INTERVAL_DAYS[box - 1] * DAY
    attempts.append(attempt(ended=9.0, correct=True))
    assert schedule(attempts, 0.0) == []
    attempts.append(attempt(ended=10.0, correct=True))
    assert schedule(attempts, 0.0) == []


def test_a_wrong_attempt_sends_the_item_back_to_box_one() -> None:
    attempts = [attempt(ended=0.0), attempt(ended=1.0, correct=True)]
    assert only(attempts).box == 2
    attempts.append(attempt(ended=2.0, wrong=1, found=0, missed=0))
    assert only(attempts).box == 1
    # A learned item that is missed again returns.
    learned = [attempt(ended=0.0)] + [
        attempt(ended=float(n), correct=True) for n in range(1, 6)
    ]
    assert schedule(learned, 0.0) == []
    assert only([*learned, attempt(ended=9.0)]).box == 1


def test_correct_attempts_before_the_first_miss_are_ignored() -> None:
    item = only([attempt(ended=0.0, correct=True), attempt(ended=1.0)])
    assert item.box == 1


def test_attempts_are_folded_oldest_first() -> None:
    late_wrong, early_right = attempt(ended=5.0), attempt(ended=1.0, correct=True)
    assert only([late_wrong, early_right]).box == 1


def test_due_items_come_first_oldest_due_first() -> None:
    now = 10 * DAY
    items = schedule(
        [
            attempt("find:soon", now - 0.5 * DAY),
            attempt("find:old", now - 5 * DAY),
            attempt("find:older", now - 6 * DAY),
            attempt("find:later", now - 0.1 * DAY),
        ],
        now,
    )
    assert [i.key for i in items] == [
        "find:older",
        "find:old",
        "find:soon",
        "find:later",
    ]
    assert (
        due_count([attempt("find:old", now - 5 * DAY), attempt("find:x", now)], now)
        == 1
    )
    assert due_count([], now) == 0


def test_finds_and_quizzes_with_one_key_are_separate_items() -> None:
    items = schedule([attempt("k"), attempt("k", kind=PuzzleKind.QUIZ)], 0.0)
    assert {i.kind for i in items} == {PuzzleKind.FIND, PuzzleKind.QUIZ}


def test_other_kinds_of_attempts_are_not_reviewed() -> None:
    other: Any = "probability"
    assert schedule([replace(attempt(), kind=other)], 0.0) == []


# Rebuilding.


def test_a_find_attempt_rebuilds_with_its_kind_and_key() -> None:
    puzzle = rebuild(attempt("find:r:1"))
    assert puzzle is not None
    assert (puzzle.kind, puzzle.key, puzzle.position) == (
        PuzzleKind.FIND,
        "find:r:1",
        POSITION,
    )
    assert puzzle.title.startswith("Review")
    assert rebuild(attempt(position=Position(ONE_TWO_ONE, frozenset({4})))) is None


def test_a_quiz_attempt_rebuilds_at_its_tier() -> None:
    quiz = quiz_puzzle(_generated(), random.Random(1), "q")
    assert quiz.tier is not None
    logged = attempt(
        quiz.key, kind=PuzzleKind.QUIZ, position=quiz.position, data={"tier": quiz.tier}
    )
    puzzle = rebuild(logged)
    assert puzzle is not None
    assert (puzzle.kind, puzzle.key, puzzle.tier) == (
        PuzzleKind.QUIZ,
        quiz.key,
        quiz.tier,
    )
    assert puzzle.required == quiz.required
    assert puzzle.limit == QUIZ_SECONDS


def test_a_quiz_attempt_without_a_valid_tier_is_rebuilt_at_the_full_tier() -> None:
    for data in ({}, {"tier": "x"}, {"tier": 9}, {"tier": True}):
        logged = attempt("quiz:k", kind=PuzzleKind.QUIZ, data=data)
        puzzle = rebuild(logged)
        assert puzzle is not None and puzzle.tier == 3
    # A tier that proves nothing here gives no puzzle.
    assert rebuild(attempt("quiz:k", kind=PuzzleKind.QUIZ, data={"tier": 0})) is None


# The dealer and the runner.


def test_the_dealer_deals_due_items_once_each_and_then_nothing() -> None:
    log_attempts: list[Attempt] = [
        attempt("find:a", 0.0),
        attempt("find:b", 1.0),
        attempt("find:c", 2 * DAY),
    ]

    class Memory:
        def attempts(self) -> list[Attempt]:
            return log_attempts

    now = [1.5 * DAY]
    deal: Any = review_dealer(Memory(), lambda: now[0])  # type: ignore[arg-type]
    assert deal(NEVER).key == "find:a"
    assert deal(NEVER).key == "find:b"
    assert deal(NEVER) is None
    now[0] = 3 * DAY
    assert deal(NEVER).key == "find:c"
    assert deal(NEVER) is None


def test_the_dealer_skips_items_that_cannot_be_rebuilt(tmp_path: Path) -> None:
    log = PracticeLog(tmp_path)
    log.append(attempt("find:bad", 0.0, position=Position(ONE_TWO_ONE, frozenset({4}))))
    log.append(attempt("find:ok", 1.0))
    puzzle = review_dealer(log, lambda: 2 * DAY)(NEVER)
    assert puzzle is not None and puzzle.key == "find:ok"
    assert review_dealer(PracticeLog(tmp_path / "none"), lambda: 2 * DAY)(NEVER) is None


def test_the_empty_text_says_when_the_next_item_is_due(tmp_path: Path) -> None:
    log = PracticeLog(tmp_path)
    assert "Nothing is scheduled" in empty_text(log, 0.0)
    log.append(attempt("find:a", 0.0))
    assert empty_text(log, 0.5 * DAY - 1).endswith(
        "The next of 1 puzzle is due in 12 h."
    )
    assert "within the hour" in empty_text(log, DAY - 60)
    assert "in 1 d" in empty_text(log, 0.0)
    log.append(attempt("find:b", 3 * DAY))
    assert "The next of 2 puzzles" in empty_text(log, 0.0)
    assert "within the hour" in empty_text(log, 2 * DAY)


def test_a_review_run_logs_review_attempts_and_moves_the_item_on(
    tmp_path: Path,
) -> None:
    log = PracticeLog(tmp_path)
    log.append(attempt("find:a", 0.0))
    now = [2 * DAY]
    run = review_runner(log, executor=Immediate(), wall=lambda: now[0])
    assert run.kind is None
    run.next()
    assert run.text()
    run.poll()
    assert run.stage is Stage.SHOWING
    assert run.text().startswith("Review: find the move. You guessed here")
    assert run.pick(1)
    last = list(log.attempts())[-1]
    assert (last.key, last.correct, last.data["review"]) == ("find:a", True, True)
    assert only(list(log.attempts())).box == 2
    run.next()
    run.poll()
    assert run.stage is Stage.EMPTY
    assert "Nothing is due now" in run.text()


def test_a_quiz_review_keeps_its_limit_and_logs_the_tier(tmp_path: Path) -> None:
    quiz = quiz_puzzle(_generated(), random.Random(1), "q")
    log = PracticeLog(tmp_path)
    log.append(
        attempt(
            quiz.key,
            0.0,
            kind=PuzzleKind.QUIZ,
            position=quiz.position,
            data={"tier": quiz.tier},
        )
    )
    clock = [0.0]
    run = review_runner(
        log, executor=Immediate(), clock=lambda: clock[0], wall=lambda: 2 * DAY
    )
    run.next()
    run.poll()
    assert run.remaining() == QUIZ_SECONDS
    run.picked = frozenset(quiz.required)
    run.finish()
    last = list(log.attempts())[-1]
    assert last.kind is PuzzleKind.QUIZ and last.correct
    assert last.data["review"] is True and last.data["tier"] == quiz.tier


def test_the_default_executor_deals_a_review(tmp_path: Path) -> None:
    log = PracticeLog(tmp_path)
    log.append(attempt("find:a", 0.0))
    run = review_runner(log, wall=lambda: 2 * DAY)
    try:
        run.next()
        while not run.poll():
            pass
        assert run.puzzle is not None
    finally:
        run.close()
