"""Goals: targets the player sets, with progress worked out from history.

A goal is one of a few fixed kinds at one level. The targets are kept in
``goals.json`` next to the history directory; progress is never stored,
it is read from the statistics, which are folded from the history, so
it follows the games that count (unassisted, preset levels).
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from generator import Level

from .files import write_atomic
from .stats import Stats

GOALS_VERSION = 1


class GoalKind(StrEnum):
    """What a goal asks for."""

    WIN_STREAK = "win_streak"
    BEST_TIME = "best_time"
    WINS = "wins"


@dataclass(frozen=True, slots=True)
class Goal:
    """A target at a level: a streak length, a time in seconds or a win count."""

    kind: GoalKind
    level: Level
    target: float

    def __post_init__(self) -> None:
        """Check the target.

        Raises:
            ValueError: The target is not positive, or is not a whole
                number for a streak or win count.
        """
        if not self.target > 0:
            raise ValueError("A goal's target must be positive")
        if self.kind is not GoalKind.BEST_TIME and self.target != int(self.target):
            raise ValueError("A streak or win count must be a whole number")

    @property
    def text(self) -> str:
        """Describe the goal.

        Returns:
            A phrase such as ``Win 5 in a row at Beginner``.
        """
        level = self.level.value.title()
        if self.kind is GoalKind.WIN_STREAK:
            return f"Win {self.target:g} in a row at {level}"
        if self.kind is GoalKind.BEST_TIME:
            return f"Win {level} in under {self.target:g} s"
        return f"Win {self.target:g} games at {level}"

    def to_json(self) -> dict[str, Any]:
        """Encode for storage.

        Returns:
            JSON-ready mapping.
        """
        return {
            "kind": self.kind.value,
            "level": self.level.value,
            "target": self.target,
        }

    @classmethod
    def from_json(cls, data: Any) -> Goal:
        """Decode a stored goal.

        Args:
            data: Decoded JSON.

        Returns:
            The goal.

        Raises:
            ValueError: The data is not a goal.
        """
        try:
            target = data["target"]
            if type(target) not in (int, float):
                raise ValueError("A goal's target must be a number")
            return cls(GoalKind(data["kind"]), Level(data["level"]), float(target))
        except (KeyError, TypeError) as error:
            raise ValueError(f"Malformed goal: {error!r}") from error


@dataclass(frozen=True, slots=True)
class Progress:
    """How far a goal has come.

    ``current`` is the best streak, the win count or the best time (None
    before a win). ``fraction`` runs from 0 to 1.
    """

    current: float | None
    done: bool
    fraction: float

    @property
    def text(self) -> str:
        """Describe the progress.

        Returns:
            ``done``, or the share reached as a percentage.
        """
        return "done" if self.done else f"{self.fraction * 100:.0f}%"


def progress(goal: Goal, stats: Stats) -> Progress:
    """Work out a goal's progress.

    Args:
        goal: The goal.
        stats: Statistics folded from the history.

    Returns:
        Its progress.
    """
    entry = stats.level(goal.level)
    if goal.kind is GoalKind.BEST_TIME:
        best = entry.best_time
        if best is None:
            return Progress(None, False, 0.0)
        return Progress(best, best < goal.target, min(1.0, goal.target / best))
    current = float(
        entry.best_streak if goal.kind is GoalKind.WIN_STREAK else entry.won
    )
    return Progress(current, current >= goal.target, min(1.0, current / goal.target))


def parse_goal(kind: GoalKind, level: Level, text: str) -> Goal:
    """Build a goal from what the player typed.

    Args:
        kind: What the goal asks for.
        level: The level it is for.
        text: The target as typed.

    Returns:
        The goal.

    Raises:
        ValueError: The text is not a usable target; the message says why.
    """
    try:
        target = float(text)
    except ValueError:
        raise ValueError("Enter the target as a number.") from None
    try:
        return Goal(kind, level, target)
    except ValueError:
        if kind is GoalKind.BEST_TIME:
            raise ValueError("The time must be more than 0 seconds.") from None
        raise ValueError("Enter a whole number above 0.") from None


def goals_path(stats_path: Path) -> Path:
    """Return where goals are kept for a statistics file.

    Args:
        stats_path: The statistics file.

    Returns:
        ``goals.json`` next to it.
    """
    return stats_path.parent / "goals.json"


class GoalStore:
    """The player's goals, saved to a file whenever they change."""

    def __init__(self, path: Path) -> None:
        """Load goals; a missing or unreadable file gives none.

        Args:
            path: The goals file.
        """
        self.path = path
        self.goals: list[Goal] = _load(path)

    def add(self, goal: Goal) -> bool:
        """Add a goal and save.

        Args:
            goal: The goal.

        Returns:
            False when the same goal was already there.

        Raises:
            OSError: The file could not be written.
        """
        if goal in self.goals:
            return False
        self.goals.append(goal)
        self._save()
        return True

    def remove(self, goal: Goal) -> None:
        """Remove a goal and save; an unknown goal is ignored.

        Args:
            goal: The goal.

        Raises:
            OSError: The file could not be written.
        """
        if goal in self.goals:
            self.goals.remove(goal)
            self._save()

    def _save(self) -> None:
        data = {"version": GOALS_VERSION, "goals": [g.to_json() for g in self.goals]}
        write_atomic(self.path, json.dumps(data, indent=1).encode("utf-8"))


def _load(path: Path) -> list[Goal]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["version"] != GOALS_VERSION:
            return []
        return _unique(Goal.from_json(g) for g in data["goals"])
    except OSError, ValueError, KeyError, TypeError:
        return []


def _unique(goals: Iterable[Goal]) -> list[Goal]:
    return list(dict.fromkeys(goals))
