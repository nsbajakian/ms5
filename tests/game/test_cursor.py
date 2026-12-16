from __future__ import annotations

import pytest

from board import Grid
from game import CURSOR_KEYS, AKey, KeyboardCursor, a_key_action
from game.cursor import SHIFT_MASK

GRID = Grid(5, 4)


@pytest.mark.parametrize(
    ("state", "action"),
    [
        (0, AKey.STEP),
        (0x2, AKey.STEP),  # Caps Lock alone: the keysym is "A", still a step
        (SHIFT_MASK, AKey.AUTOPLAY),
        (SHIFT_MASK | 0x2, AKey.AUTOPLAY),  # Shift with Caps Lock
        (0x4, AKey.STEP),  # Control
    ],
)
def test_a_key_action(state: int, action: AKey) -> None:
    assert a_key_action(state) is action


def test_cursor_keys_are_unit_steps() -> None:
    assert set(CURSOR_KEYS) == {"Left", "Right", "Up", "Down"}
    assert sorted(CURSOR_KEYS.values()) == [(-1, 0), (0, -1), (0, 1), (1, 0)]


def test_starts_hidden() -> None:
    cursor = KeyboardCursor()
    assert cursor.cell is None
    assert cursor.pointer is None


def test_first_move_shows_the_cursor_in_the_middle() -> None:
    cursor = KeyboardCursor()
    assert cursor.move(GRID, 1, 0) == GRID.cell(2, 2)
    assert cursor.cell == GRID.cell(2, 2)


def test_first_move_shows_the_cursor_under_the_pointer() -> None:
    cursor = KeyboardCursor()
    cursor.point(GRID.cell(4, 0))
    assert cursor.move(GRID, -1, 1) == GRID.cell(4, 0)


def test_pointer_off_a_smaller_board_falls_back_to_the_middle() -> None:
    cursor = KeyboardCursor()
    cursor.point(Grid(30, 16).size - 1)
    assert cursor.move(GRID, 0, 1) == GRID.cell(2, 2)


def test_pointer_on_the_last_cell_is_used() -> None:
    cursor = KeyboardCursor()
    cursor.point(GRID.size - 1)
    assert cursor.move(GRID, 0, 0) == GRID.size - 1


def test_later_moves_step_one_cell() -> None:
    cursor = KeyboardCursor()
    cursor.move(GRID, 0, 0)
    assert cursor.move(GRID, 1, 0) == GRID.cell(3, 2)
    assert cursor.move(GRID, 0, -1) == GRID.cell(3, 1)
    assert cursor.move(GRID, -1, 0) == GRID.cell(2, 1)
    assert cursor.move(GRID, 0, 1) == GRID.cell(2, 2)


@pytest.mark.parametrize(
    ("start", "step", "end"),
    [
        ((0, 1), (-1, 0), (0, 1)),
        ((4, 1), (1, 0), (4, 1)),
        ((2, 0), (0, -1), (2, 0)),
        ((2, 3), (0, 1), (2, 3)),
        ((0, 0), (-1, -1), (0, 0)),
        ((4, 3), (1, 1), (4, 3)),
        ((1, 1), (-5, 9), (0, 3)),
    ],
)
def test_moves_stop_at_the_edges(
    start: tuple[int, int], step: tuple[int, int], end: tuple[int, int]
) -> None:
    cursor = KeyboardCursor()
    cursor.cell = GRID.cell(*start)
    assert cursor.move(GRID, *step) == GRID.cell(*end)


def test_hide_reports_whether_it_was_shown() -> None:
    cursor = KeyboardCursor()
    assert not cursor.hide()
    cursor.move(GRID, 0, 0)
    assert cursor.hide()
    assert cursor.cell is None
    assert not cursor.hide()


def test_point_remembers_the_cell_and_hides_the_cursor() -> None:
    cursor = KeyboardCursor()
    assert not cursor.point(3)
    assert cursor.pointer == 3
    cursor.move(GRID, 0, 0)
    assert cursor.cell == 3
    assert cursor.point(None)
    assert cursor.cell is None
    assert cursor.pointer is None
    assert cursor.move(GRID, 0, 0) == GRID.cell(2, 2)
