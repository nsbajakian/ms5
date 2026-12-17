"""A window summarizing the sitting: games, times and deductions.

It is opened from the Game menu, and once when the app quits; closing
it then finishes quitting. The text is refreshed while games are still
being analyzed in the background.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from typing import Final

from game import Sitting

from .darkmode import enable_dark_title_bar
from .theme import Theme

REFRESH_MS: Final = 500


class SittingWindow:
    """Show ``Sitting.text`` and keep it current."""

    def __init__(
        self,
        root: tk.Tk,
        theme: Theme,
        sitting: Sitting,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        """Open the window.

        Args:
            root: Main window.
            theme: Colors.
            sitting: The sitting to describe.
            on_close: Called after the window closes; when given, the
                button reads Quit.
        """
        self._sitting = sitting
        self._on_close = on_close
        self.window = tk.Toplevel(root)
        self.window.title("This sitting")
        self.window.configure(bg=theme.background)
        enable_dark_title_bar(self.window)
        self.text = tk.StringVar(value=sitting.text())
        tk.Label(
            self.window,
            textvariable=self.text,
            justify="left",
            anchor="w",
            bg=theme.background,
            fg=theme.text,
            font=("TkDefaultFont", 12),
        ).pack(padx=12, pady=(12, 4), anchor="w")
        label = "Close" if on_close is None else "Quit"
        self.button = tk.Button(self.window, text=label, command=self.close)
        self.button.pack(pady=(4, 12))
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self._after = self.window.after(REFRESH_MS, self._refresh)

    def _refresh(self) -> None:
        self.text.set(self._sitting.text())
        self._after = self.window.after(REFRESH_MS, self._refresh)

    def close(self) -> None:
        """Close the window, then call ``on_close`` if given."""
        self.window.after_cancel(self._after)
        self.window.destroy()
        if self._on_close is not None:
            self._on_close()
