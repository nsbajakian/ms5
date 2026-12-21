"""The ghost strip: your progress against your best run at the same time."""

from __future__ import annotations

import tkinter as tk

from game import Ghost

from .theme import FONT_SMALL, Theme

HEIGHT = 34
MARGIN = 12
TRACK_Y = 9


class GhostStrip:
    """A thin progress track with two markers and a line of text.

    The solid marker is the share of safe cells open now; the outlined
    one is where the best run was at the same game-clock time. The strip
    is packed only while there is a ghost to show.
    """

    def __init__(self, parent: tk.Misc, theme: Theme, after: tk.Misc) -> None:
        """Create the strip, hidden.

        Args:
            parent: Containing widget.
            theme: Colors.
            after: Widget the strip is packed below when shown.
        """
        self._theme = theme
        self._after = after
        self.canvas = tk.Canvas(
            parent, height=HEIGHT, bg=theme.background, highlightthickness=0
        )
        self.shown = False
        # What was drawn last; None while hidden.
        self.ghost: Ghost | None = None
        self._width = 0

    def set_width(self, width: int) -> None:
        """Match the board's width.

        Args:
            width: Width in pixels.
        """
        self._width = width
        self.canvas.configure(width=width)

    def show(self, ghost: Ghost | None) -> None:
        """Draw the ghost, or hide the strip when there is none.

        Args:
            ghost: What to draw; None hides the strip.
        """
        self.ghost = ghost
        if ghost is None:
            if self.shown:
                self.canvas.pack_forget()
                self.shown = False
            return
        if not self.shown:
            self.canvas.pack(fill="x", after=self._after)
            self.shown = True
        theme = self._theme
        canvas = self.canvas
        canvas.delete("all")
        left, right = MARGIN, max(self._width - MARGIN, MARGIN + 1)
        canvas.create_line(left, TRACK_Y, right, TRACK_Y, fill=theme.outline, width=3)
        x = left + (right - left) * ghost.mine
        canvas.create_line(left, TRACK_Y, x, TRACK_Y, fill=theme.flag, width=3)
        gx = left + (right - left) * ghost.ghost
        canvas.create_oval(
            gx - 5, TRACK_Y - 5, gx + 5, TRACK_Y + 5, outline=theme.text, width=2
        )
        canvas.create_oval(
            x - 4, TRACK_Y - 4, x + 4, TRACK_Y + 4, fill=theme.flag, outline=""
        )
        canvas.create_text(
            left,
            HEIGHT - 8,
            text=ghost.text,
            anchor="w",
            fill=theme.text,
            font=FONT_SMALL,
        )
