"""Goals and their progress."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from game import Outcome, Stats
from game.goals import Goal, GoalKind, GoalStore, goals_path, parse_goal, progress
from generator import Level

BEGINNER = Level.BEGINNER


def stats_with(times: list[float | None]) -> Stats:
    stats = Stats()
    for seconds in times:
        outcome = Outcome.LOST if seconds is None else Outcome.WON
        stats.record(BEGINNER, outcome, seconds, assisted=False)
    return stats


def test_streak_progress() -> None:
    goal = Goal(GoalKind.WIN_STREAK, BEGINNER, 4)
    stats = stats_with([9.0, 9.0, None, 9.0, 9.0, 9.0])
    result = progress(goal, stats)
    assert (result.current, result.done, result.fraction) == (3.0, False, 0.75)
    assert result.text == "75%"
    done = progress(goal, stats_with([9.0] * 5))
    assert done.done and done.fraction == 1.0 and done.text == "done"


def test_win_count_progress() -> None:
    goal = Goal(GoalKind.WINS, BEGINNER, 10)
    assert progress(goal, stats_with([5.0] * 5)).fraction == 0.5
    assert progress(goal, Stats()).current == 0.0


def test_best_time_progress() -> None:
    goal = Goal(GoalKind.BEST_TIME, BEGINNER, 30)
    assert progress(goal, Stats()).current is None
    assert progress(goal, Stats()).fraction == 0.0
    slow = progress(goal, stats_with([60.0]))
    assert (slow.current, slow.done, slow.fraction) == (60.0, False, 0.5)
    assert progress(goal, stats_with([60.0, 29.9])).done
    assert not progress(goal, stats_with([30.0])).done


def test_text() -> None:
    assert Goal(GoalKind.WIN_STREAK, BEGINNER, 5).text == "Win 5 in a row at Beginner"
    assert Goal(GoalKind.BEST_TIME, Level.EXPERT, 90.5).text == (
        "Win Expert in under 90.5 s"
    )
    assert Goal(GoalKind.WINS, BEGINNER, 3).text == "Win 3 games at Beginner"


@pytest.mark.parametrize(
    ("kind", "target"),
    [
        (GoalKind.WINS, 0),
        (GoalKind.WINS, -2),
        (GoalKind.WINS, float("nan")),
        (GoalKind.WINS, 2.5),
        (GoalKind.WIN_STREAK, 1.5),
    ],
)
def test_bad_targets_are_rejected(kind: GoalKind, target: float) -> None:
    with pytest.raises(ValueError):
        Goal(kind, BEGINNER, target)


def test_goal_json() -> None:
    goal = Goal(GoalKind.BEST_TIME, BEGINNER, 42.5)
    assert Goal.from_json(goal.to_json()) == goal
    for bad in (
        {"kind": "x", "level": "beginner", "target": 1},
        {"kind": "wins", "level": "x", "target": 1},
        {"kind": "wins", "level": "beginner", "target": "1"},
        {"kind": "wins", "level": "beginner", "target": True},
        {"kind": "wins", "level": "beginner"},
        None,
    ):
        with pytest.raises(ValueError):
            Goal.from_json(bad)


def test_store_adds_removes_and_persists(tmp_path: Path) -> None:
    path = goals_path(tmp_path / "stats.json")
    assert path == tmp_path / "goals.json"
    store = GoalStore(path)
    assert store.goals == []
    wins = Goal(GoalKind.WINS, BEGINNER, 3)
    assert store.add(wins)
    assert not store.add(wins)
    assert store.add(Goal(GoalKind.WIN_STREAK, BEGINNER, 2))
    assert GoalStore(path).goals == store.goals
    store.remove(wins)
    store.remove(wins)
    assert [g.kind for g in GoalStore(path).goals] == [GoalKind.WIN_STREAK]


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"version": 2, "goals": []}',
        '{"version": 1, "goals": [{"kind": "x"}]}',
        '{"version": 1}',
    ],
)
def test_unreadable_files_give_no_goals(tmp_path: Path, text: str) -> None:
    path = tmp_path / "goals.json"
    path.write_text(text)
    assert GoalStore(path).goals == []


def test_duplicates_in_the_file_collapse(tmp_path: Path) -> None:
    path = tmp_path / "goals.json"
    goal: dict[str, Any] = {"kind": "wins", "level": "beginner", "target": 3}
    path.write_text(json.dumps({"version": 1, "goals": [goal, goal]}))
    assert len(GoalStore(path).goals) == 1


def test_parse_goal() -> None:
    assert parse_goal(GoalKind.WINS, BEGINNER, " 5 ") == Goal(
        GoalKind.WINS, BEGINNER, 5
    )
    assert parse_goal(GoalKind.BEST_TIME, BEGINNER, "42.5").target == 42.5
    with pytest.raises(ValueError, match="number"):
        parse_goal(GoalKind.WINS, BEGINNER, "many")
    with pytest.raises(ValueError, match="whole number"):
        parse_goal(GoalKind.WIN_STREAK, BEGINNER, "2.5")
    with pytest.raises(ValueError, match="seconds"):
        parse_goal(GoalKind.BEST_TIME, BEGINNER, "0")
