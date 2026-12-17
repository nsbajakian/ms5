"""Lessons: one per rule, from Zero to Global.

A lesson is a short text, the rule's patterns from the library
(``game.patterns``), then puzzles, and the rule's drill at the end.

Lesson puzzles come from fresh drill boards of the rule
(``game.training.DRILLS``), shown just before a proof step of the rule.
The player picks every cell the open numbers prove with rules up to
the lesson's tier, untimed. A position is used only when the hardest
rule those cells need is the lesson's own, so a Subset puzzle is not
solved by Zero alone, nor does it need Overlap. Since a safe cell found
at the lowest tier always comes from Zero, the Full lesson asks for the
mines instead.

Progress comes from the practice log: a lesson's count is the number of
different lesson puzzles solved (a correct attempt), and the lesson is
passed at ``LESSON_GOAL``. Lesson attempts are not put on the review
schedule.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Final

from generator import GeneratedBoard, Generator
from solver import RULE_TIERS, Rule, Solver

from .patterns import Pattern, patterns_for
from .positions import Position, deductions, position_at_step
from .practice_log import Attempt, PuzzleKind
from .puzzles import Canceled, Dealer, Puzzle, fresh_board
from .skills import proving_rule
from .training import DRILLS, Drill

# Different puzzles to solve to pass a lesson.
LESSON_GOAL: Final = 5
# A lesson puzzle asks for at most this many cells when it can.
LESSON_MAX_CELLS: Final = 8
# Proof points tried on one board.
LESSON_TRIES: Final = 12
# Boards tried before giving up on a puzzle.
LESSON_BOARDS: Final = 3
KEY_PREFIX: Final = "lesson"


@dataclass(frozen=True, slots=True)
class Lesson:
    """One rule's lesson: its text, patterns, puzzles and drill."""

    number: int
    rule: Rule
    text: str

    @property
    def title(self) -> str:
        """Name the lesson.

        Returns:
            For example ``Lesson 3: Subset``.
        """
        return f"Lesson {self.number}: {self.rule.value}"

    @property
    def patterns(self) -> tuple[Pattern, ...]:
        """Return the rule's patterns.

        Returns:
            Patterns, in library order.
        """
        return patterns_for(self.rule)

    @property
    def drill(self) -> Drill:
        """Return the rule's drill, played at the end of the lesson.

        Returns:
            The drill.
        """
        return DRILLS[self.rule]

    @property
    def mines(self) -> bool:
        """Report whether the lesson's puzzles ask for mines.

        Returns:
            True for the Full lesson.
        """
        return self.rule is Rule.FULL


LESSONS: Final[tuple[Lesson, ...]] = tuple(
    Lesson(number, rule, text)
    for number, (rule, text) in enumerate(
        (
            (
                Rule.ZERO,
                "A number counts the mines among the cells around it. Once it "
                "touches as many known mines as it shows, it needs no more: "
                "every other hidden cell around it is safe. Flagging the mines "
                "you find makes this easy to see.",
            ),
            (
                Rule.FULL,
                "When a number has exactly as many hidden cells around it as "
                "it shows, every one of them is a mine. Look for numbers in "
                "corners and against walls, where few cells are left.",
            ),
            (
                Rule.SUBSET,
                "Compare two numbers. When every hidden cell of one also "
                "touches the other, the first one's mines lie in the shared "
                "cells, and the second one's other cells hold the difference "
                "between the two numbers. A difference of 0 makes them all "
                "safe; a difference as large as their count makes them all "
                "mines.",
            ),
            (
                Rule.OVERLAP,
                "Two numbers share some hidden cells, and each has cells of "
                "its own. The shared cells hold no more mines than either "
                "number allows, and at least what each number cannot fit in "
                "its own cells. When those bounds leave one side no choice, "
                "its own cells are all safe or all mines.",
            ),
            (
                Rule.REGION,
                "Sometimes no two numbers settle anything, but a group of "
                "three or more does. Try every way to place mines around the "
                "group that fits all of its numbers: a cell that is safe in "
                "every way is safe, and a cell that is a mine in every way is "
                "a mine.",
            ),
            (
                Rule.GLOBAL,
                "Near the end, count the mines left. If the numbers need all "
                "of them, every hidden cell away from the numbers is safe. If "
                "the numbers leave more mines than they can hold, the cells "
                "away from them take the rest.",
            ),
        ),
        start=1,
    )
)


def lesson_of(rule: Rule) -> Lesson:
    """Return a rule's lesson.

    Args:
        rule: The rule.

    Returns:
        The lesson.
    """
    return LESSONS[list(Rule).index(rule)]


def lesson_key(rule: Rule, position: Position) -> str:
    """Name a lesson puzzle.

    Args:
        rule: The lesson's rule.
        position: The puzzle's position.

    Returns:
        ``lesson:<rule>:<position key>``.
    """
    return f"{KEY_PREFIX}:{rule.value}:{position.key()}"


def rule_of_key(key: str) -> Rule | None:
    """Read the lesson's rule back from a lesson puzzle's key.

    Args:
        key: A puzzle key.

    Returns:
        The rule, or None when the key is not a lesson's.
    """
    parts = key.split(":")
    if len(parts) != 3 or parts[0] != KEY_PREFIX:
        return None
    try:
        return Rule(parts[1])
    except ValueError:
        return None


def lesson_from_position(
    lesson: Lesson, position: Position, title: str
) -> Puzzle | None:
    """Make a lesson puzzle from a position.

    Args:
        lesson: The lesson.
        position: What the player sees.
        title: What to call the puzzle.

    Returns:
        The puzzle, or None when the position proves nothing at the
        lesson's tier or does not need the lesson's rule.
    """
    tier = RULE_TIERS[lesson.rule]
    solver = Solver(max_tier=tier)
    proof = deductions(position, solver)
    required = proof.mines if lesson.mines else proof.safe
    if not required:
        return None
    if proving_rule(position.state(), required, solver) is not lesson.rule:
        return None
    full = deductions(position, Solver())
    return Puzzle(
        PuzzleKind.LESSON,
        lesson_key(lesson.rule, position),
        title,
        position,
        full.mines if lesson.mines else full.safe,
        required,
        proof,
        lesson.rule,
        None,
        int(tier),
        lesson.mines,
    )


def lesson_puzzle(
    lesson: Lesson, generated: GeneratedBoard, rng: random.Random, title: str
) -> Puzzle | None:
    """Pick a lesson puzzle from a board, just before one of its rule's steps.

    Up to ``LESSON_TRIES`` points are tried in random order. The first
    puzzle asking for at most ``LESSON_MAX_CELLS`` cells is used, or else
    the one asking for the fewest.

    Args:
        lesson: The lesson.
        generated: A board with its proof.
        rng: Chooses the order of the points.
        title: What to call the puzzle.

    Returns:
        The puzzle, or None when no point gives one.
    """
    points = [
        i for i, step in enumerate(generated.proof.steps) if step.rule is lesson.rule
    ]
    rng.shuffle(points)
    best: Puzzle | None = None
    for point in points[:LESSON_TRIES]:
        puzzle = lesson_from_position(lesson, position_at_step(generated, point), title)
        if puzzle is None:
            continue
        if len(puzzle.required) <= LESSON_MAX_CELLS:
            return puzzle
        if best is None or len(puzzle.required) < len(best.required):
            best = puzzle
    return best


def lesson_dealer(
    lesson: Lesson,
    seeds: Callable[[], int] = time.time_ns,
    generator: Generator | None = None,
) -> Dealer:
    """Deal lesson puzzles from fresh drill boards of the lesson's rule.

    Args:
        lesson: The lesson.
        seeds: Seeds for the boards.
        generator: Generator to use; a sequential one if omitted.

    Returns:
        A dealer; it gives None when no puzzle could be made.
    """
    making = generator or Generator()

    def deal(canceled: Canceled) -> Puzzle | None:
        for _ in range(LESSON_BOARDS):
            if canceled():
                return None
            fresh = fresh_board(lesson.drill.preset, seeds, making)
            if fresh is None:
                return None
            puzzle = lesson_puzzle(lesson, *fresh, lesson.title)
            if puzzle is not None:
                return puzzle
        return None

    return deal


def solved_counts(attempts: Iterable[Attempt]) -> dict[Rule, int]:
    """Count the different lesson puzzles solved, per lesson.

    Args:
        attempts: Every attempt in the practice log.

    Returns:
        A count for every rule.
    """
    solved: dict[Rule, set[str]] = {rule: set() for rule in Rule}
    for attempt in attempts:
        if attempt.kind is not PuzzleKind.LESSON or not attempt.correct:
            continue
        rule = rule_of_key(attempt.key)
        if rule is not None:
            solved[rule].add(attempt.key)
    return {rule: len(keys) for rule, keys in solved.items()}


class LessonBook:
    """What the lessons window shows: a lesson, one of its patterns, progress.

    Progress is read from the log when the book opens and on ``refresh``.
    The book opens at the first lesson not yet passed.
    """

    def __init__(self, attempts: Callable[[], Iterable[Attempt]]) -> None:
        """Open the book.

        Args:
            attempts: Reads every attempt in the practice log.
        """
        self._attempts = attempts
        self.solved = solved_counts(attempts())
        start = next((i for i, item in enumerate(LESSONS) if not self.passed(item)), 0)
        self.lesson = LESSONS[start]
        self.pattern_index = 0
        self.answer_shown = False

    def refresh(self) -> None:
        """Read the progress from the log again."""
        self.solved = solved_counts(self._attempts())

    def passed(self, lesson: Lesson) -> bool:
        """Report whether a lesson's puzzles are done.

        Args:
            lesson: The lesson.

        Returns:
            True once ``LESSON_GOAL`` puzzles are solved.
        """
        return self.solved[lesson.rule] >= LESSON_GOAL

    def choose(self, index: int) -> None:
        """Open a lesson at its first pattern.

        Args:
            index: The lesson's place in ``LESSONS``.
        """
        self.lesson = LESSONS[index]
        self.pattern_index = 0
        self.answer_shown = False

    @property
    def pattern(self) -> Pattern:
        """Return the pattern being shown.

        Returns:
            The pattern.
        """
        return self.lesson.patterns[self.pattern_index]

    def step_pattern(self, delta: int) -> bool:
        """Move to another of the lesson's patterns, hiding the answer.

        Args:
            delta: -1 for the previous pattern, 1 for the next.

        Returns:
            True when there was a pattern to move to.
        """
        index = self.pattern_index + delta
        if not 0 <= index < len(self.lesson.patterns):
            return False
        self.pattern_index = index
        self.answer_shown = False
        return True

    def toggle_answer(self) -> None:
        """Show or hide the pattern's conclusion and why it holds."""
        self.answer_shown = not self.answer_shown

    def label(self, lesson: Lesson) -> str:
        """Name a lesson for the list, with its progress.

        Args:
            lesson: The lesson.

        Returns:
            For example ``3. Subset (2 of 5)`` or ``1. Zero (passed)``.
        """
        progress = (
            "passed"
            if self.passed(lesson)
            else f"{self.solved[lesson.rule]} of {LESSON_GOAL}"
        )
        return f"{lesson.number}. {lesson.rule.value} ({progress})"

    def pattern_heading(self) -> str:
        """Name the pattern being shown and its place in the lesson.

        Returns:
            For example ``Pattern 2 of 4: 1-2 at the wall``.
        """
        count = len(self.lesson.patterns)
        return f"Pattern {self.pattern_index + 1} of {count}: {self.pattern.name}"

    def pattern_text(self) -> str:
        """Explain the pattern, or ask the player to work it out first.

        Returns:
            Plain text.
        """
        if self.answer_shown:
            return self.pattern.text
        return "Which cells do the numbers decide? Work it out, then press Show answer."

    def progress_text(self) -> str:
        """Say how far the lesson's puzzles are, and what comes next.

        Returns:
            Plain text.
        """
        lesson = self.lesson
        solved = self.solved[lesson.rule]
        if self.passed(lesson):
            return (
                f"Passed: {solved} puzzles solved. Finish with the "
                f"{lesson.drill.label}, a game that needs the rule."
            )
        task = "mines" if lesson.mines else "safe cells"
        return (
            f"Puzzles: find the {task} on fresh boards. Solved {solved} of "
            f"{LESSON_GOAL}; then play the {lesson.drill.label}."
        )
