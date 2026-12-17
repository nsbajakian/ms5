"""The weekly plan: a few tasks for the week, from your weakest rules.

A week starts on Monday at midnight, local time. The plan is built from
what was known when the week started, so it stays the same all week:

- The focus is the two rules ``Ratings.weakest`` picks from the ratings
  of the games that ended before the week (``game.rating``).
- For each focus rule: win ``DRILL_WINS`` of its drills, and pass its
  lesson (``game.lessons``), or, once it was passed, solve
  ``LESSON_PUZZLES`` more of its lesson puzzles.
- Review the puzzles that were due when the week started, up to
  ``REVIEW_CAP`` (``game.review``); no task when none were due.
- A level goal. The level is the hardest one you had won (unassisted)
  before the week, Beginner before any win. With at least
  ``ADVANCE_GAMES`` of its last ``RECENT_GAMES`` games played and half
  of them won, the goal is one win at the next level; otherwise it is
  ``LEVEL_WINS`` wins at the level.

Progress is folded from this week's games and attempts: unassisted
wins, correct lesson attempts and review attempts. A lesson's progress
is its whole count, since passing it is not a weekly matter. Nothing is
stored.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from datetime import time as clock_time
from enum import StrEnum
from typing import Final

from generator import Level
from solver import Rule

from .history import GameRecord, Mode, ModeKind, Outcome
from .lessons import LESSON_GOAL, lesson_of, rule_of_key, solved_counts
from .practice_log import Attempt, PuzzleKind
from .rating import Ratings, rate
from .review import due_count
from .training import DRILLS

DRILL_WINS: Final = 2
LESSON_PUZZLES: Final = 3
REVIEW_CAP: Final = 10
LEVEL_WINS: Final = 3
RECENT_GAMES: Final = 20
ADVANCE_GAMES: Final = 10
ADVANCE_RATE: Final = 0.5


def week_start(now: float) -> float:
    """Find when the week of a moment began.

    Args:
        now: Epoch seconds.

    Returns:
        Epoch seconds of the Monday midnight before it, local time.
    """
    day = datetime.fromtimestamp(now).date()
    monday = day - timedelta(days=day.weekday())
    return datetime.combine(monday, clock_time()).timestamp()


class TaskKind(StrEnum):
    """What a task asks for."""

    DRILL = "drill"
    LESSON = "lesson"
    PUZZLES = "puzzles"
    REVIEW = "review"
    LEVEL = "level"


@dataclass(frozen=True, slots=True)
class Task:
    """One task of the week, with its progress.

    ``rule`` is set for drill and lesson tasks, ``level`` for the level
    goal.
    """

    kind: TaskKind
    text: str
    done: int
    target: int
    rule: Rule | None = None
    level: Level | None = None

    @property
    def complete(self) -> bool:
        """Report whether the task is done.

        Returns:
            True once the target is reached.
        """
        return self.done >= self.target

    @property
    def progress(self) -> str:
        """Describe the progress.

        Returns:
            ``done``, or for example ``1 of 3``.
        """
        return "done" if self.complete else f"{self.done} of {self.target}"

    @property
    def action(self) -> str:
        """Name the button that starts the task.

        Returns:
            A short label.
        """
        return {
            TaskKind.DRILL: "Play",
            TaskKind.LESSON: "Lesson…",
            TaskKind.PUZZLES: "Puzzles…",
            TaskKind.REVIEW: "Review…",
            TaskKind.LEVEL: "Play",
        }[self.kind]


@dataclass(frozen=True, slots=True)
class WeekPlan:
    """The week's focus and tasks.

    ``before`` holds the ratings when the week started, which chose the
    focus, and ``now`` the ratings as they are.
    """

    start: float
    focus: tuple[Rule, ...]
    before: Ratings
    now: Ratings
    tasks: tuple[Task, ...]

    @property
    def heading(self) -> str:
        """Name the week.

        Returns:
            For example ``Week of Monday 14 December``.
        """
        day = datetime.fromtimestamp(self.start)
        return f"Week of {day:%A} {day.day} {day:%B}"

    def focus_lines(self) -> list[str]:
        """Describe each focus rule's rating, then and now.

        Returns:
            One line per rule, such as ``Subset: 1432 at the start, 1460 now``.
        """
        lines = []
        for rule in self.focus:
            then = self.before.rules.get(rule)
            current = self.now.rules.get(rule)
            if then is None and current is None:
                lines.append(f"{rule.value}: not met yet")
            elif then is None:
                assert current is not None
                lines.append(f"{rule.value}: new this week, {current.text} now")
            else:
                now_text = "-" if current is None else current.text
                lines.append(f"{rule.value}: {then.text} at the start, {now_text} now")
        return lines

    @property
    def summary(self) -> str:
        """Count the tasks done.

        Returns:
            For example ``2 of 6 tasks done.`` or a line of praise.
        """
        done = sum(task.complete for task in self.tasks)
        if done == len(self.tasks):
            return "Every task is done. Well played!"
        return f"{done} of {len(self.tasks)} tasks done."


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def _wins(records: Iterable[GameRecord], key: str) -> int:
    return sum(
        1
        for r in records
        if r.mode.key == key and r.outcome is Outcome.WON and not r.assisted
    )


def _level_task(earlier: list[GameRecord], week: list[GameRecord]) -> Task:
    games = [r for r in earlier if r.mode.kind is ModeKind.LEVEL and not r.assisted]
    levels = list(Level)
    won = [
        levels.index(r.level)
        for r in games
        if r.outcome is Outcome.WON and r.level is not None
    ]
    level = levels[max(won, default=0)]
    recent = [r for r in games if r.level is level][-RECENT_GAMES:]
    wins = sum(r.outcome is Outcome.WON for r in recent)
    target = LEVEL_WINS
    text = f"Win {target} games at {level.value.title()}"
    next_index = levels.index(level) + 1
    if (
        next_index < len(levels)
        and len(recent) >= ADVANCE_GAMES
        and wins >= ADVANCE_RATE * len(recent)
    ):
        level = levels[next_index]
        target = 1
        text = f"Win a game at {level.value.title()}"
    done = _wins(week, Mode.of_level(level).key)
    return Task(TaskKind.LEVEL, text, min(done, target), target, level=level)


def _rule_tasks(
    rule: Rule,
    week: list[GameRecord],
    earlier_attempts: list[Attempt],
    attempts: list[Attempt],
    start: float,
) -> list[Task]:
    drill = DRILLS[rule]
    wins = _wins(week, drill.mode.key)
    tasks = [
        Task(
            TaskKind.DRILL,
            f"Win {DRILL_WINS} {drill.label}s",
            min(wins, DRILL_WINS),
            DRILL_WINS,
            rule=rule,
        )
    ]
    lesson = lesson_of(rule)
    if solved_counts(earlier_attempts)[rule] < LESSON_GOAL:
        solved = min(solved_counts(attempts)[rule], LESSON_GOAL)
        tasks.append(
            Task(
                TaskKind.LESSON,
                f"Pass {lesson.title}",
                solved,
                LESSON_GOAL,
                rule=rule,
            )
        )
        return tasks
    solved_keys = {
        a.key
        for a in attempts
        if a.ended >= start
        and a.kind is PuzzleKind.LESSON
        and a.correct
        and rule_of_key(a.key) is rule
    }
    tasks.append(
        Task(
            TaskKind.PUZZLES,
            f"Solve {LESSON_PUZZLES} more {rule.value} lesson puzzles",
            min(len(solved_keys), LESSON_PUZZLES),
            LESSON_PUZZLES,
            rule=rule,
        )
    )
    return tasks


def _review_task(
    earlier: list[Attempt], attempts: list[Attempt], start: float
) -> Task | None:
    due = min(due_count(earlier, start), REVIEW_CAP)
    if not due:
        return None
    reviewed = {
        (a.kind, a.key)
        for a in attempts
        if a.ended >= start and a.data.get("review") is True
    }
    text = f"Review {_plural(due, 'puzzle')} that came due"
    return Task(TaskKind.REVIEW, text, min(len(reviewed), due), due)


def weekly_plan(
    records: Iterable[GameRecord], attempts: Iterable[Attempt], now: float
) -> WeekPlan:
    """Build this week's plan and fold its progress.

    Args:
        records: History records, oldest first.
        attempts: The practice log, oldest first.
        now: Epoch seconds.

    Returns:
        The plan.
    """
    start = week_start(now)
    history = list(records)
    earlier = [r for r in history if r.ended < start]
    week = [r for r in history if r.ended >= start]
    log = list(attempts)
    earlier_log = [a for a in log if a.ended < start]
    before = rate(history, before=start)
    focus = before.weakest()
    tasks: list[Task] = []
    for rule in focus:
        tasks += _rule_tasks(rule, week, earlier_log, log, start)
    review = _review_task(earlier_log, log, start)
    if review is not None:
        tasks.append(review)
    tasks.append(_level_task(earlier, week))
    return WeekPlan(start, focus, before, rate(history), tuple(tasks))
