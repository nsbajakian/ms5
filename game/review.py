"""Spaced repetition: missed puzzles come back on a Leitner schedule.

The schedule is folded from the practice log and keeps no state of its
own. An item is a puzzle key (find the move or the quiz) with at least
one attempt that was not correct. Folding the item's attempts, oldest
first, a wrong attempt puts it in box 1 and a correct one moves it up a
box. The item is due once its last attempt ended ``INTERVAL_DAYS`` for
its box ago. A correct attempt in box 5 means it is learned and it
leaves the schedule (a later wrong attempt brings it back). A key that
was only ever answered correctly is never reviewed.

A review rebuilds the puzzle from the position its latest attempt
logged, keeping the kind and the key, so the answer is folded back into
the same item. Review attempts carry ``"review": true`` in their data.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from concurrent.futures import Executor
from dataclasses import dataclass
from typing import Final

from solver import Tier

from .practice_log import Attempt, PracticeLog, PuzzleKind
from .puzzles import (
    Canceled,
    Dealer,
    Puzzle,
    PuzzleRunner,
    find_puzzle,
    quiz_from_position,
)

DAY: Final = 86400.0
# Days to wait in boxes 1 to 5.
INTERVAL_DAYS: Final = (1, 2, 4, 8, 16)
TOP_BOX: Final = len(INTERVAL_DAYS)
# Quiz attempts logged before the tier was kept are rebuilt at this tier.
FULL_TIER: Final = 3
REVIEWED: Final = frozenset({PuzzleKind.FIND, PuzzleKind.QUIZ})
TITLES: Final = {
    PuzzleKind.FIND: "Review: find the move",
    PuzzleKind.QUIZ: "Review: quiz",
}


@dataclass(frozen=True, slots=True)
class ReviewItem:
    """One puzzle on the schedule.

    ``box`` is 1 to 5, ``due`` the epoch time it falls due and ``latest``
    the most recent attempt (which holds the position to rebuild from).
    """

    key: str
    kind: PuzzleKind
    box: int
    due: float
    latest: Attempt

    def is_due(self, now: float) -> bool:
        """Report whether the item can be reviewed now.

        Args:
            now: Epoch seconds.

        Returns:
            True when its due time has been reached.
        """
        return self.due <= now


def _fold(attempts: list[Attempt]) -> ReviewItem | None:
    # Attempts at one key, oldest first. Box 0 means "nothing missed yet".
    box = 0
    for attempt in attempts:
        if not attempt.correct:
            box = 1
        elif box:
            box += 1
    last = attempts[-1]
    if not box or box > TOP_BOX:
        return None
    due = last.ended + INTERVAL_DAYS[box - 1] * DAY
    return ReviewItem(last.key, last.kind, box, due, last)


def schedule(attempts: Iterable[Attempt], now: float) -> list[ReviewItem]:
    """Fold the practice log into the review schedule.

    Args:
        attempts: Every attempt, oldest first.
        now: Epoch seconds. Items that are due come first.

    Returns:
        The items not yet learned, due ones first and then by due time
        (the one waiting longest first).
    """
    by_key: dict[tuple[PuzzleKind, str], list[Attempt]] = {}
    for attempt in attempts:
        if attempt.kind in REVIEWED:
            by_key.setdefault((attempt.kind, attempt.key), []).append(attempt)
    items = [
        item
        for group in by_key.values()
        if (item := _fold(sorted(group, key=lambda a: a.ended))) is not None
    ]
    return sorted(items, key=lambda item: (not item.is_due(now), item.due))


def due_count(attempts: Iterable[Attempt], now: float) -> int:
    """Count the items that can be reviewed now.

    Args:
        attempts: Every attempt, oldest first.
        now: Epoch seconds.

    Returns:
        How many items are due.
    """
    return sum(1 for item in schedule(attempts, now) if item.is_due(now))


def rebuild(attempt: Attempt) -> Puzzle | None:
    """Rebuild the puzzle an attempt was made at.

    Args:
        attempt: A find or quiz attempt.

    Returns:
        The puzzle, with the attempt's kind and key; None when the
        position no longer yields one. A quiz attempt without a tier is
        rebuilt at the full tier.
    """
    title = TITLES[attempt.kind]
    if attempt.kind is PuzzleKind.FIND:
        return find_puzzle(attempt.position, attempt.key, title)
    tier = attempt.data.get("tier")
    if type(tier) is not int or tier not in Tier:
        tier = FULL_TIER
    return quiz_from_position(attempt.position, tier, attempt.key, title)


def review_dealer(log: PracticeLog, wall: Callable[[], float] = time.time) -> Dealer:
    """Deal the due items, one at a time.

    The schedule is read again for every puzzle, so an answer moves its
    item on. An item dealt in this sitting is not dealt again, even when
    it was skipped.

    Args:
        log: The practice log.
        wall: Epoch seconds.

    Returns:
        A dealer; it gives None when nothing is due.
    """
    dealt: set[tuple[PuzzleKind, str]] = set()

    def deal(_canceled: Canceled) -> Puzzle | None:
        now = wall()
        for item in schedule(log.attempts(), now):
            if not item.is_due(now):
                return None
            if (item.kind, item.key) in dealt:
                continue
            dealt.add((item.kind, item.key))
            puzzle = rebuild(item.latest)
            if puzzle is not None:
                return puzzle
        return None

    return deal


def empty_text(log: PracticeLog, now: float) -> str:
    """Say why nothing is due.

    Args:
        log: The practice log.
        now: Epoch seconds.

    Returns:
        When the next item falls due, or that nothing is scheduled.
    """
    items = schedule(log.attempts(), now)
    if not items:
        return (
            "Nothing is scheduled for review. Puzzles you miss in Find the "
            "move or the Flash quiz come back here after a day."
        )
    wait = max(items[0].due - now, 0.0)
    if wait < 3600:
        span = "within the hour"
    elif wait < DAY:
        span = f"in {round(wait / 3600)} h"
    else:
        span = f"in {round(wait / DAY)} d"
    count = len(items)
    noun = "puzzle" if count == 1 else "puzzles"
    return f"Nothing is due now. The next of {count} {noun} is due {span}."


def review_runner(
    log: PracticeLog,
    *,
    executor: Executor | None = None,
    clock: Callable[[], float] = time.monotonic,
    wall: Callable[[], float] = time.time,
) -> PuzzleRunner:
    """Make a runner that deals the puzzles due for review.

    Args:
        log: The practice log, read for the schedule and written to.
        executor: Runs the dealing; one thread if omitted.
        clock: Monotonic time in seconds.
        wall: Epoch time in seconds.

    Returns:
        A runner whose attempts are marked as reviews.
    """
    return PuzzleRunner(
        None,
        review_dealer(log, wall),
        log,
        empty=lambda: empty_text(log, wall()),
        executor=executor,
        clock=clock,
        wall=wall,
    )
