"""Board code window: copy the current board's code, or play a pasted one."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from .theme import GAP, Theme
from .widgets import button, button_row, entry, frame, label, section, window

TITLE = "Board code"
CODE_WIDTH = 44


class CodeWindow:
    """Show the board's code beside a field for a code to play."""

    def __init__(
        self,
        parent: tk.Misc,
        theme: Theme,
        code: str | None,
        play: Callable[[str], bool],
    ) -> None:
        """Open the window.

        Args:
            parent: The main window.
            theme: Colors.
            code: The current board's code, or None when it has none yet.
            play: Plays a pasted code; True when it was accepted.
        """
        self.window = window(parent, theme, TITLE)
        self._play = play
        here = section(self.window, theme, "This board", first=True)
        self.code = tk.StringVar(value=code or "")
        if code is None:
            label(
                here, theme, "A board gets its code at the first click.", secondary=True
            ).pack(fill="x")
            self.copy_button = None
        else:
            row = frame(here, theme)
            row.pack(fill="x")
            shown = entry(row, self.code, width=CODE_WIDTH)
            shown.configure(state="readonly")
            shown.pack(side="left", fill="x", expand=True)
            self.copy_button = button(row, "Copy", self.copy)
            self.copy_button.pack(side="left", padx=(GAP, 0))
        there = section(self.window, theme, "Play a code")
        self.pasted = tk.StringVar()
        field = entry(there, self.pasted, width=CODE_WIDTH)
        field.pack(fill="x")
        field.bind("<Return>", lambda _event: self.play())
        label(
            there,
            theme,
            "A board chosen by code counts as assisted, like an opened save.",
            secondary=True,
        ).pack(fill="x", pady=(GAP, 0))
        button_row(
            self.window, theme, [("Play", self.play)], close=self.close, primary=True
        )
        field.focus_set()

    def copy(self) -> None:
        """Put the board's code on the clipboard."""
        self.window.clipboard_clear()
        self.window.clipboard_append(self.code.get())

    def play(self) -> None:
        """Play the pasted code, closing the window when it is accepted."""
        if self._play(self.pasted.get()):
            self.close()

    def close(self) -> None:
        """Close the window."""
        self.window.destroy()
