"""Effective numbers and the flag check's pure functions."""

from __future__ import annotations

from board import Grid
from game import FlagWarnings, effective_numbers, flag_warnings

GRID = Grid(3, 3)


def test_effective_numbers_subtract_adjacent_flags() -> None:
    revealed = {3: 1, 4: 2, 5: 1, 6: 0}
    assert effective_numbers(GRID, revealed, {0, 2}) == {3: 0, 4: 0, 5: 0}
    assert effective_numbers(GRID, revealed, {1}) == {3: 0, 4: 1, 5: 0}
    # Two flags next to a 1: negative, shown in the warning color.
    assert effective_numbers(GRID, revealed, {0, 1})[3] == -1


def test_zero_clues_show_only_when_a_flag_touches_them() -> None:
    assert effective_numbers(GRID, {6: 0, 7: 0}, set()) == {}
    assert effective_numbers(GRID, {6: 0, 7: 0}, {3}) == {6: -1, 7: -1}


def test_without_flags_the_numbers_are_the_clues() -> None:
    assert effective_numbers(GRID, {3: 1, 4: 2}, set()) == {3: 1, 4: 2}


def test_flag_warnings_find_proven_safe_flags_and_over_flagged_numbers() -> None:
    revealed = {3: 1, 4: 2, 5: 1}
    found = flag_warnings(GRID, revealed, {0, 1}, {1})
    assert found == FlagWarnings(frozenset({1}), frozenset({3}))
    assert not found.empty
    ok = flag_warnings(GRID, revealed, {0, 2}, {1})
    assert ok.empty
