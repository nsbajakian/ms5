"""The weekly plan: its focus, tasks and progress folded from the logs."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Any

from game import AssistKind, GameRecord, Mode, Outcome
from game.lessons import LESSON_GOAL
from game.practice_log import Attempt, PuzzleKind
from game.rating import rate
from game.training import DRILLS
from game.weekly import (
    ADVANCE_GAMES,
    DRILL_WINS,
    LESSON_PUZZLES,
    LEVEL_WINS,
    REVIEW_CAP,
    Task,
    TaskKind,
    WeekPlan,
    week_start,
    weekly_plan,
)
from generator import Level
from solver import Rule
from tests.game.test_bests import make
from tests.game.test_charts import analyzed
from tests.game.test_review import POSITION

# Thursday 17 December 2026, in the afternoon; the week began on Monday.
NOW = datetime(2026, 12, 17, 15, 30).timestamp()
START = datetime(2026, 12, 14).timestamp()
BEFORE = START - 3600.0
DURING = START + 3600.0


def record(
    mode: Mode,
    ended: float = DURING,
    outcome: Outcome = Outcome.WON,
    assisted: bool = False,
) -> GameRecord:
    assists = (AssistKind.HINT_CELL,) if assisted else ()
    return replace(make(mode=mode, outcome=outcome, assists=assists), ended=ended)


def drill(rule: Rule, **changes: Any) -> GameRecord:
    return record(DRILLS[rule].mode, **changes)


def level(at: Level, **changes: Any) -> GameRecord:
    return record(Mode.of_level(at), **changes)


def attempt(
    key: str,
    ended: float = DURING,
    kind: PuzzleKind = PuzzleKind.LESSON,
    correct: bool = True,
    review: bool = False,
) -> Attempt:
    return Attempt.new(
        kind=kind,
        key=key,
        ended=ended,
        seconds=1.0,
        position=POSITION,
        picked=(),
        found=1,
        missed=0 if correct else 1,
        wrong=0,
        data={"review": True} if review else None,
    )


def lesson(rule: Rule, number: int, ended: float = DURING) -> Attempt:
    return attempt(f"lesson:{rule.value}:{number}", ended)


def plan(records: list[GameRecord], attempts: list[Attempt] | None = None) -> WeekPlan:
    return weekly_plan(records, attempts or [], NOW)


def kinds(week: WeekPlan) -> list[tuple[TaskKind, Rule | None]]:
    return [(task.kind, task.rule) for task in week.tasks]


def task(week: WeekPlan, kind: TaskKind, rule: Rule | None = None) -> Task:
    return next(t for t in week.tasks if t.kind is kind and t.rule is rule)


def weak(rule: Rule, ended: float = BEFORE) -> GameRecord:
    # A game in which every chance at the rule was missed.
    return replace(analyzed(make(), **{rule.value: (0, 5, 0.0)}), ended=ended)


def test_the_week_starts_on_monday_at_midnight() -> None:
    assert week_start(NOW) == START
    assert week_start(START) == START
    assert week_start(START - 1) == datetime(2026, 12, 7).timestamp()


def test_a_first_week_teaches_the_first_rules_at_beginner() -> None:
    week = plan([])
    assert week.start == START
    assert week.heading == "Week of Monday 14 December"
    assert week.focus == (Rule.ZERO, Rule.FULL)
    assert kinds(week) == [
        (TaskKind.DRILL, Rule.ZERO),
        (TaskKind.LESSON, Rule.ZERO),
        (TaskKind.DRILL, Rule.FULL),
        (TaskKind.LESSON, Rule.FULL),
        (TaskKind.LEVEL, None),
    ]
    assert [t.text for t in week.tasks] == [
        f"Win {DRILL_WINS} Zero drills",
        "Pass Lesson 1: Zero",
        f"Win {DRILL_WINS} Full drills",
        "Pass Lesson 2: Full",
        f"Win {LEVEL_WINS} games at Beginner",
    ]
    assert week.focus_lines() == ["Zero: not met yet", "Full: not met yet"]
    assert week.summary == "0 of 5 tasks done."


def test_the_focus_is_chosen_when_the_week_starts() -> None:
    records = [weak(Rule.SUBSET), weak(Rule.REGION), weak(Rule.OVERLAP, DURING)]
    week = plan(records)
    assert week.focus == (Rule.SUBSET, Rule.REGION)
    before = week.before.rules[Rule.SUBSET].text
    assert week.focus_lines() == [
        f"Subset: {before} at the start, {before} now",
        f"Region: {week.now.rules[Rule.REGION].text} at the start, "
        f"{week.now.rules[Rule.REGION].text} now",
    ]
    assert Rule.OVERLAP in week.now.rules
    assert Rule.OVERLAP not in week.before.rules


def test_a_focus_rule_met_this_week_shows_its_new_rating() -> None:
    week = plan([weak(Rule.ZERO, DURING)])
    assert week.focus == (Rule.ZERO, Rule.FULL)
    rating = rate([weak(Rule.ZERO)]).rules[Rule.ZERO].text
    assert week.focus_lines()[0] == f"Zero: new this week, {rating} now"


def test_drill_wins_this_week_count() -> None:
    records = [
        drill(Rule.ZERO, ended=BEFORE),
        drill(Rule.ZERO, assisted=True),
        drill(Rule.ZERO, outcome=Outcome.LOST),
        drill(Rule.ZERO),
        drill(Rule.FULL),
        drill(Rule.FULL),
        drill(Rule.FULL),
    ]
    week = plan(records)
    zero = task(week, TaskKind.DRILL, Rule.ZERO)
    full = task(week, TaskKind.DRILL, Rule.FULL)
    assert (zero.done, zero.complete, zero.progress) == (1, False, "1 of 2")
    assert (full.done, full.complete, full.progress) == (DRILL_WINS, True, "done")


def test_a_lesson_counts_every_puzzle_solved_until_passed() -> None:
    attempts = [
        lesson(Rule.ZERO, 1, BEFORE),
        lesson(Rule.ZERO, 2),
        lesson(Rule.ZERO, 2),
    ]
    week = plan([], attempts)
    assert task(week, TaskKind.LESSON, Rule.ZERO).done == 2
    many = [lesson(Rule.ZERO, n) for n in range(LESSON_GOAL + 2)]
    assert task(plan([], many), TaskKind.LESSON, Rule.ZERO).complete
    assert task(plan([], many), TaskKind.LESSON, Rule.ZERO).done == LESSON_GOAL


def test_a_lesson_passed_before_the_week_asks_for_more_puzzles() -> None:
    attempts = [lesson(Rule.ZERO, n, BEFORE) for n in range(LESSON_GOAL)]
    attempts += [
        lesson(Rule.ZERO, 100),
        lesson(Rule.ZERO, 100),
        lesson(Rule.ZERO, 0),
        lesson(Rule.FULL, 101),
        attempt("lesson:Zero:102", correct=False),
        attempt("find:a", kind=PuzzleKind.FIND),
    ]
    week = plan([], attempts)
    puzzles = task(week, TaskKind.PUZZLES, Rule.ZERO)
    assert puzzles.text == f"Solve {LESSON_PUZZLES} more Zero lesson puzzles"
    assert puzzles.done == 2
    assert task(week, TaskKind.LESSON, Rule.FULL).done == 1
    done = [lesson(Rule.ZERO, n) for n in range(200, 200 + LESSON_PUZZLES + 1)]
    assert task(plan([], attempts + done), TaskKind.PUZZLES, Rule.ZERO).complete


def test_reviews_due_at_the_start_of_the_week_are_a_task() -> None:
    missed = [
        attempt(f"find:{n}", BEFORE - 2 * 86400, PuzzleKind.FIND, correct=False)
        for n in range(3)
    ]
    # Missed this week: not due when the week started.
    late = attempt("find:late", DURING, PuzzleKind.FIND, correct=False)
    reviews = [
        attempt("find:0", DURING, PuzzleKind.FIND, review=True),
        attempt("find:0", DURING + 1, PuzzleKind.FIND, review=True),
        # Before the week: not this week's progress.
        attempt("find:other", BEFORE, PuzzleKind.FIND, review=True),
    ]
    week = plan([], [*missed, late, *reviews])
    review = task(week, TaskKind.REVIEW)
    assert review.text == "Review 3 puzzles that came due"
    assert (review.done, review.target) == (1, 3)
    assert TaskKind.REVIEW not in [t.kind for t in plan([]).tasks]
    one = plan([], missed[:1])
    assert task(one, TaskKind.REVIEW).text == "Review 1 puzzle that came due"


def test_reviews_are_capped() -> None:
    missed = [
        attempt(f"find:{n}", BEFORE - 2 * 86400, PuzzleKind.FIND, correct=False)
        for n in range(REVIEW_CAP + 5)
    ]
    reviews = [
        attempt(f"find:{n}", DURING, PuzzleKind.FIND, review=True)
        for n in range(REVIEW_CAP + 2)
    ]
    review = task(plan([], missed + reviews), TaskKind.REVIEW)
    assert (review.done, review.target, review.complete) == (
        REVIEW_CAP,
        REVIEW_CAP,
        True,
    )


def test_the_level_goal_is_the_hardest_level_won() -> None:
    records = [
        level(Level.EXPERT, ended=BEFORE, outcome=Outcome.LOST),
        level(Level.ADVANCED, ended=BEFORE, assisted=True),
        level(Level.INTERMEDIATE, ended=BEFORE),
        level(Level.INTERMEDIATE),
        level(Level.INTERMEDIATE, assisted=True),
        level(Level.BEGINNER),
    ]
    goal = task(plan(records), TaskKind.LEVEL)
    assert goal.text == f"Win {LEVEL_WINS} games at Intermediate"
    assert (goal.level, goal.done) == (Level.INTERMEDIATE, 1)


def test_a_good_record_at_the_level_aims_one_higher() -> None:
    games = [level(Level.ADVANCED, ended=BEFORE) for _ in range(ADVANCE_GAMES // 2)]
    games += [
        level(Level.ADVANCED, ended=BEFORE, outcome=Outcome.LOST)
        for _ in range(ADVANCE_GAMES - len(games))
    ]
    goal = task(plan(games), TaskKind.LEVEL)
    assert goal.text == "Win a game at Expert"
    assert (goal.level, goal.target) == (Level.EXPERT, 1)
    won = task(plan([*games, level(Level.EXPERT)]), TaskKind.LEVEL)
    assert won.complete
    # One loss more and half are no longer won.
    worse = [*games, level(Level.ADVANCED, ended=BEFORE, outcome=Outcome.LOST)]
    assert task(plan(worse), TaskKind.LEVEL).level is Level.ADVANCED
    # Too few games to judge.
    assert task(plan(games[1:]), TaskKind.LEVEL).level is Level.ADVANCED


def test_master_has_no_level_above() -> None:
    games = [level(Level.MASTER, ended=BEFORE) for _ in range(ADVANCE_GAMES)]
    assert task(plan(games), TaskKind.LEVEL).level is Level.MASTER


def test_a_week_with_every_task_done_says_so() -> None:
    records = [drill(rule) for rule in (Rule.ZERO, Rule.FULL) for _ in range(2)]
    records += [level(Level.BEGINNER) for _ in range(LEVEL_WINS)]
    attempts = [
        lesson(rule, n) for rule in (Rule.ZERO, Rule.FULL) for n in range(LESSON_GOAL)
    ]
    week = plan(records, attempts)
    assert week.summary == "Every task is done. Well played!"


def test_each_task_names_its_button() -> None:
    labels = {kind: Task(kind, "", 0, 1).action for kind in TaskKind}
    assert labels == {
        TaskKind.DRILL: "Play",
        TaskKind.LESSON: "Lesson…",
        TaskKind.PUZZLES: "Puzzles…",
        TaskKind.REVIEW: "Review…",
        TaskKind.LEVEL: "Play",
    }
