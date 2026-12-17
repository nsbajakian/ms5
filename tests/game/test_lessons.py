"""Lessons: their puzzles, progress and the book the window shows."""

from __future__ import annotations

import itertools
import random
from dataclasses import replace
from pathlib import Path

import pytest

from game import lessons as lessons_module
from game.lessons import (
    LESSON_GOAL,
    LESSONS,
    LessonBook,
    lesson_dealer,
    lesson_from_position,
    lesson_key,
    lesson_of,
    lesson_puzzle,
    rule_of_key,
    solved_counts,
)
from game.patterns import PATTERNS, Pattern
from game.positions import position_at_step
from game.practice_log import Attempt, PracticeLog, PuzzleKind
from game.puzzles import PuzzleRunner, grade
from generator import GenerationRequest, Generator
from solver import Rule
from tests.game.test_puzzles import Failing, Immediate

GENERATED = Generator().generate(
    GenerationRequest(9, 9, 14, 40, lesson_of(Rule.SUBSET).drill.preset.difficulty)
)


def named(name: str) -> Pattern:
    return next(p for p in PATTERNS if p.name == name)


def attempt(key: str, missed: int = 0, kind: PuzzleKind = PuzzleKind.LESSON) -> Attempt:
    return Attempt.new(
        kind=kind,
        key=key,
        ended=1.0,
        seconds=1.0,
        position=named("1-2-1 between walls").position,
        picked=(),
        found=1,
        missed=missed,
        wrong=0,
    )


def solved(rule: Rule, count: int) -> list[Attempt]:
    return [attempt(f"lesson:{rule.value}:{n}") for n in range(count)]


def test_one_lesson_per_rule_in_order() -> None:
    assert [lesson.rule for lesson in LESSONS] == list(Rule)
    assert [lesson.number for lesson in LESSONS] == [1, 2, 3, 4, 5, 6]
    subset = lesson_of(Rule.SUBSET)
    assert subset.title == "Lesson 3: Subset"
    assert subset.drill.rule is Rule.SUBSET
    assert all(p.rule is Rule.SUBSET for p in subset.patterns)
    assert [lesson.mines for lesson in LESSONS] == [rule is Rule.FULL for rule in Rule]


def test_lesson_keys_name_their_rule() -> None:
    position = named("1-2-1 between walls").position
    key = lesson_key(Rule.OVERLAP, position)
    assert key == f"lesson:Overlap:{position.key()}"
    assert rule_of_key(key) is Rule.OVERLAP
    assert rule_of_key("quiz:Overlap:x") is None
    assert rule_of_key("lesson:Nope:x") is None
    assert rule_of_key("lesson:Overlap") is None


def test_a_lesson_puzzle_from_a_position() -> None:
    position = named("1-2-1 between walls").position
    puzzle = lesson_from_position(lesson_of(Rule.SUBSET), position, "Lesson")
    assert puzzle is not None
    assert puzzle.kind is PuzzleKind.LESSON
    assert puzzle.key == lesson_key(Rule.SUBSET, position)
    assert puzzle.required == puzzle.answers == {4}
    assert puzzle.rule is Rule.SUBSET
    assert puzzle.limit is None
    assert puzzle.tier == 1
    assert not puzzle.mines
    assert grade(puzzle, {4, 3}).wrong == {3}
    assert grade(puzzle, set()).missed == {4}


def test_the_full_lesson_asks_for_mines() -> None:
    pattern = named("Two at the wall")
    puzzle = lesson_from_position(lesson_of(Rule.FULL), pattern.position, "Lesson")
    assert puzzle is not None
    assert puzzle.mines
    assert pattern.mines <= puzzle.required
    assert puzzle.required <= pattern.position.board.mines


def test_a_position_that_needs_another_rule_is_refused() -> None:
    position = named("1-2-1 between walls").position
    # Zero proves nothing here, and Overlap is more than the cells need.
    assert lesson_from_position(lesson_of(Rule.ZERO), position, "L") is None
    assert lesson_from_position(lesson_of(Rule.OVERLAP), position, "L") is None


def test_a_puzzle_from_a_board_needs_the_lesson_s_rule() -> None:
    puzzle = lesson_puzzle(lesson_of(Rule.SUBSET), GENERATED, random.Random(1), "L")
    assert puzzle is not None
    assert puzzle.rule is Rule.SUBSET
    assert len(puzzle.required) <= lessons_module.LESSON_MAX_CELLS


def test_without_a_small_puzzle_the_fewest_cells_win(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(lessons_module, "LESSON_MAX_CELLS", 0)
    monkeypatch.setattr(lessons_module, "LESSON_TRIES", 100)
    lesson = lesson_of(Rule.SUBSET)
    best = lesson_puzzle(lesson, GENERATED, random.Random(1), "L")
    assert best is not None
    sizes = [
        len(puzzle.required)
        for point, step in enumerate(GENERATED.proof.steps)
        if step.rule is Rule.SUBSET
        and (
            puzzle := lesson_from_position(
                lesson, position_at_step(GENERATED, point), "L"
            )
        )
        is not None
    ]
    assert len(set(sizes)) > 1
    assert len(best.required) == min(sizes)


def test_a_board_without_the_rule_gives_no_puzzle() -> None:
    lesson = lesson_of(Rule.GLOBAL)
    assert lesson_puzzle(lesson, GENERATED, random.Random(1), "L") is None


def test_the_dealer_deals_from_drill_boards() -> None:
    seeds = itertools.count(1)
    for lesson in LESSONS:
        puzzle = lesson_dealer(lesson, seeds=lambda: next(seeds))(lambda: False)
        assert puzzle is not None
        assert puzzle.rule is lesson.rule
        assert puzzle.title == lesson.title
        assert puzzle.mines is lesson.mines


def test_the_dealer_gives_up(monkeypatch: pytest.MonkeyPatch) -> None:
    lesson = lesson_of(Rule.ZERO)
    assert lesson_dealer(lesson, generator=Failing(3))(lambda: False) is None
    assert lesson_dealer(lesson)(lambda: True) is None
    monkeypatch.setattr(lessons_module, "lesson_puzzle", lambda *_: None)
    assert lesson_dealer(lesson)(lambda: False) is None


def test_progress_counts_different_solved_puzzles() -> None:
    attempts = [
        *solved(Rule.ZERO, 2),
        attempt("lesson:Zero:0"),
        attempt("lesson:Zero:9", missed=1),
        attempt("lesson:Nope:1"),
        attempt("lesson:Full:1", kind=PuzzleKind.QUIZ),
    ]
    counts = solved_counts(attempts)
    assert counts[Rule.ZERO] == 2
    assert counts[Rule.FULL] == 0
    assert set(counts) == set(Rule)


def test_a_lesson_runner_logs_its_attempts(tmp_path: Path) -> None:
    lesson = lesson_of(Rule.SUBSET)
    position = named("1-2-1 between walls").position
    puzzle = lesson_from_position(lesson, position, lesson.title)
    log = PracticeLog(tmp_path)
    run = PuzzleRunner(PuzzleKind.LESSON, lambda _c: puzzle, log, executor=Immediate())
    run.next()
    run.poll()
    assert run.text().endswith(
        "with this lesson's rules (click again to take one back), then press Done."
    )
    run.pick(4)
    run.finish()
    assert run.text().startswith("Found 1 of 1, in ")
    assert solved_counts(log.attempts())[Rule.SUBSET] == 1


def test_a_mines_puzzle_asks_for_mines_and_extra_cells_are_beyond_the_lesson(
    tmp_path: Path,
) -> None:
    lesson = lesson_of(Rule.FULL)
    puzzle = lesson_from_position(lesson, named("Two at the wall").position, "L")
    assert puzzle is not None
    extra = replace(puzzle, answers=puzzle.answers | {0})
    run = PuzzleRunner(
        PuzzleKind.LESSON, lambda _c: extra, PracticeLog(tmp_path), executor=Immediate()
    )
    run.next()
    run.poll()
    assert "prove to be a mine" in run.text()
    for cell in puzzle.required | {0}:
        run.pick(cell)
    run.finish()
    assert "1 more beyond this lesson" in run.text()


def test_the_book_opens_at_the_first_lesson_not_passed() -> None:
    book = LessonBook(lambda: solved(Rule.ZERO, LESSON_GOAL))
    assert book.lesson.rule is Rule.FULL
    everything = [a for rule in Rule for a in solved(rule, LESSON_GOAL)]
    assert LessonBook(lambda: everything).lesson.rule is Rule.ZERO


def test_the_book_steps_through_patterns() -> None:
    book = LessonBook(list)
    book.choose(2)
    assert book.lesson.rule is Rule.SUBSET
    count = len(book.lesson.patterns)
    assert book.pattern_heading() == f"Pattern 1 of {count}: 1-1 at the wall"
    assert not book.step_pattern(-1)
    assert book.pattern_text().startswith("Which cells do the numbers decide?")
    book.toggle_answer()
    assert book.pattern_text() == book.pattern.text
    assert book.step_pattern(1)
    assert not book.answer_shown
    assert book.pattern_index == 1
    book.pattern_index = count - 1
    assert not book.step_pattern(1)
    book.choose(0)
    assert book.pattern_index == 0


def test_the_book_shows_progress() -> None:
    log: list[Attempt] = solved(Rule.ZERO, 2)
    book = LessonBook(lambda: log)
    zero, full = LESSONS[0], LESSONS[1]
    assert book.label(zero) == "1. Zero (2 of 5)"
    assert book.progress_text() == (
        "Puzzles: find the safe cells on fresh boards. Solved 2 of 5; then "
        "play the Zero drill."
    )
    log.extend(solved(Rule.ZERO, 5))
    book.refresh()
    assert book.label(zero) == "1. Zero (passed)"
    assert book.progress_text() == (
        "Passed: 5 puzzles solved. Finish with the Zero drill, a game that "
        "needs the rule."
    )
    book.choose(1)
    assert book.label(full) == "2. Full (0 of 5)"
    assert "find the mines" in book.progress_text()
