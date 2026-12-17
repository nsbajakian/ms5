"""Skill ratings: one per rule, folded from the analyzed history.

A rule's rating moves like a chess rating, with each game a match
against the rule. Only unassisted games with a skill report count
(``game.skills``), in the history's order, and a game counts for a rule
when its report gives the rule a chance: a deduction found or missed.
The chances are what the board needed of the rule.

- The game's score is the share of its chances you found.
- The expected score follows the rating:
  ``1 / (1 + 10 ** ((PAR - rating) / 400))``, so a rating of ``PAR``
  expects half, 1882 expects 90% and 2104 expects 97%.
- The rating moves by ``K * weight * (score - expected)``, where the
  weight is ``chances / (chances + HALF_WEIGHT)``: a board that needed
  the rule many times counts almost fully, one that needed it once
  counts little.

Every rule starts at ``PAR``. A rule with no chance yet has no rating;
one with fewer than ``PROVISIONAL`` games is marked as new. Nothing is
stored: the ratings are worked out again from the records.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final

from solver import Rule

from .history import GameRecord
from .skills import RULE_ORDER, RuleResult, SkillReport, report_of

PAR: Final = 1500.0
K: Final = 80.0
HALF_WEIGHT: Final = 10
PROVISIONAL: Final = 5
TREND_GAMES: Final = 10
# A rating at or above this (about 97% found) leaves the weekly focus to
# rules you have not met yet.
MASTERED: Final = 2100.0
FOCUS_RULES: Final = 2
RATING_COLUMNS: Final = (
    "Rule",
    "Rating",
    f"Last {TREND_GAMES} games",
    "Games",
    "Found",
)

Point = tuple[float, float]


def expected(rating: float) -> float:
    """Return the share of a rule's deductions a rating expects you to find.

    Args:
        rating: A rule's rating.

    Returns:
        A share from 0 to 1.
    """
    return 1.0 / (1.0 + math.pow(10.0, (PAR - rating) / 400.0))


def updated(rating: float, result: RuleResult) -> float:
    """Apply one game's result at a rule.

    Args:
        rating: The rule's rating before the game.
        result: What the game's report says of the rule; it must have a
            chance (a found or missed deduction).

    Returns:
        The rating after the game.
    """
    chances = result.found + result.missed
    weight = chances / (chances + HALF_WEIGHT)
    score = result.found / chances
    return rating + K * weight * (score - expected(rating))


@dataclass(frozen=True, slots=True)
class RuleRating:
    """A rule's rating and what it was folded from.

    ``trend`` is the change over its last ``TREND_GAMES`` games.
    """

    rule: Rule
    rating: float
    games: int
    chances: int
    found: int
    trend: float

    @property
    def provisional(self) -> bool:
        """Report whether too few games count to trust the rating.

        Returns:
            True below ``PROVISIONAL`` games.
        """
        return self.games < PROVISIONAL

    @property
    def text(self) -> str:
        """Format the rating for people.

        Returns:
            For example ``1734`` or ``1580 (new)``.
        """
        text = f"{self.rating:.0f}"
        return f"{text} (new)" if self.provisional else text


def _no_rules() -> Mapping[Rule, RuleRating]:
    return MappingProxyType({})


@dataclass(frozen=True, slots=True)
class Ratings:
    """The rated rules, easiest first; a rule never given a chance is absent."""

    rules: Mapping[Rule, RuleRating] = field(default_factory=_no_rules)

    def weakest(self, count: int = FOCUS_RULES) -> tuple[Rule, ...]:
        """Pick the rules to work on.

        Rated rules below ``MASTERED`` come first, lowest first; then the
        rules not met yet, easiest first; then the mastered ones, lowest
        first. Ties go to the easier rule.

        Args:
            count: How many rules to pick.

        Returns:
            The rules, most in need first.
        """
        rated = sorted(
            self.rules.values(), key=lambda r: (r.rating, RULE_ORDER[r.rule])
        )
        below = [r.rule for r in rated if r.rating < MASTERED]
        above = [r.rule for r in rated if r.rating >= MASTERED]
        unmet = [rule for rule in Rule if rule not in self.rules]
        return tuple([*below, *unmet, *above][:count])

    def rows(self) -> list[tuple[str, ...]]:
        """Format every rule for the Statistics table (``RATING_COLUMNS``).

        Returns:
            One row per rule, easiest first; ``-`` where there is no rating.
        """
        rows: list[tuple[str, ...]] = []
        for rule in Rule:
            rating = self.rules.get(rule)
            if rating is None:
                rows.append((rule.value, "-", "-", "0", "-"))
                continue
            rows.append(
                (
                    rule.value,
                    rating.text,
                    f"{rating.trend:+.0f}",
                    str(rating.games),
                    f"{100 * rating.found / rating.chances:.0f}%",
                )
            )
        return rows


def _reports(
    records: Iterable[GameRecord], before: float | None
) -> Iterator[SkillReport]:
    for record in records:
        if record.assisted or (before is not None and record.ended >= before):
            continue
        report = report_of(record)
        if report is not None:
            yield report


@dataclass(slots=True)
class _Fold:
    """A rule's rating so far, with its history for the chart and trend."""

    rating: float = PAR
    chances: int = 0
    found: int = 0
    points: list[Point] = field(default_factory=list)

    def add(self, number: int, result: RuleResult) -> None:
        self.rating = updated(self.rating, result)
        self.chances += result.found + result.missed
        self.found += result.found
        self.points.append((float(number), self.rating))


def _fold(
    records: Iterable[GameRecord], before: float | None = None
) -> tuple[int, dict[Rule, _Fold]]:
    folds: dict[Rule, _Fold] = {}
    number = 0
    for number, report in enumerate(_reports(records, before), start=1):
        for rule, result in report.rules.items():
            if result.found + result.missed:
                folds.setdefault(rule, _Fold()).add(number, result)
    ordered = dict(sorted(folds.items(), key=lambda item: RULE_ORDER[item[0]]))
    return number, ordered


def rate(records: Iterable[GameRecord], before: float | None = None) -> Ratings:
    """Fold the history into a rating per rule.

    Args:
        records: History records, oldest first.
        before: Count only games that ended before this epoch time;
            None for all.

    Returns:
        The ratings.
    """
    _, folds = _fold(records, before)
    rated = {}
    for rule, fold in folds.items():
        ratings = [y for _, y in fold.points]
        start = [PAR, *ratings][max(0, len(ratings) - TREND_GAMES)]
        rated[rule] = RuleRating(
            rule,
            fold.rating,
            len(fold.points),
            fold.chances,
            fold.found,
            fold.rating - start,
        )
    return Ratings(MappingProxyType(rated))


def rating_lines(
    records: Iterable[GameRecord],
) -> tuple[int, dict[Rule, tuple[Point, ...]]]:
    """Trace each rule's rating over the counted games, for the chart.

    Args:
        records: History records, oldest first.

    Returns:
        The number of counted games (unassisted, with a report), and per
        rated rule, easiest first, its rating after each game that gave
        it a chance, at that game's number among the counted ones.
    """
    count, folds = _fold(records)
    return count, {rule: tuple(fold.points) for rule, fold in folds.items()}
