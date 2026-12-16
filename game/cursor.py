"""Keyboard play's decisions, kept apart from any widgets so they can be tested.

The keyboard cursor is a cell the arrow keys move and Space, Enter and F
act on. It is hidden until the first arrow press, which shows it under
the mouse pointer (or in the middle of the board) without moving it, and
mouse use or a new game hides it again. The UI draws the cursor and
passes key presses on.
"""

from __future__ import annotations

from enum import Enum

from board import Grid

SHIFT_MASK = 0x1  # Shift bit of a Tk key event's state.

# Arrow keys move the keyboard cursor; WASD and HJKL would clash with the
# A (auto step) and H (hint) shortcuts.
CURSOR_KEYS = {"Left": (-1, 0), "Right": (1, 0), "Up": (0, -1), "Down": (0, 1)}


class AKey(Enum):
    """What the A key does."""

    STEP = "step"
    AUTOPLAY = "autoplay"


def a_key_action(state: int) -> AKey:
    """Decide between one auto step (A) and toggling auto-play (Shift+A).

    Caps Lock also turns A into the ``A`` keysym, so the Shift bit of the
    key event's state decides, not the keysym.

    Args:
        state: The key event's modifier state.

    Returns:
        ``AKey.AUTOPLAY`` when Shift is held, else ``AKey.STEP``.
    """
    return AKey.AUTOPLAY if state & SHIFT_MASK else AKey.STEP


class KeyboardCursor:
    """Track the keyboard cursor and the cell under the mouse pointer."""

    def __init__(self) -> None:
        """Start hidden, with no pointer cell known."""
        # The cursor's cell, or None while hidden.
        self.cell: int | None = None
        # The cell last under the mouse pointer, or None off the board.
        self.pointer: int | None = None

    def move(self, grid: Grid, dx: int, dy: int) -> int:
        """Move the cursor, showing it first if hidden.

        The first press shows the cursor under the pointer, or in the
        middle of the board, without moving it. Later presses stop at
        the board's edges.

        Args:
            grid: Board geometry.
            dx: Columns to move (negative is left).
            dy: Rows to move (negative is up).

        Returns:
            The cursor's new cell.
        """
        if self.cell is None:
            # A pointer cell from a larger, earlier board may be off this one.
            if self.pointer is not None and self.pointer < grid.size:
                self.cell = self.pointer
            else:
                self.cell = grid.cell(grid.width // 2, grid.height // 2)
        else:
            x, y = grid.coords(self.cell)
            x = max(0, min(grid.width - 1, x + dx))
            y = max(0, min(grid.height - 1, y + dy))
            self.cell = grid.cell(x, y)
        return self.cell

    def hide(self) -> bool:
        """Hide the cursor.

        Returns:
            Whether it was shown, so the outline needs erasing.
        """
        shown = self.cell is not None
        self.cell = None
        return shown

    def point(self, cell: int | None) -> bool:
        """Record mouse movement: remember the pointer's cell, hide the cursor.

        Args:
            cell: Cell under the pointer, or None off the board.

        Returns:
            Whether the cursor was shown, so the outline needs erasing.
        """
        self.pointer = cell
        return self.hide()
