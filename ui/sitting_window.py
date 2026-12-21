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

from . import widgets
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
        # Shown at quit, it is a window of its own, so it still shows
        # when the main window is minimized.
        self.window = widgets.window(
            root,
            theme,
            "This sitting",
            on_close=self.close,
            transient=on_close is None,
        )
        self.text = tk.StringVar(self.window, value=sitting.text())
        body = widgets.section(self.window, theme, first=True)
        widgets.body_text(body, theme, textvariable=self.text, wrap=0)
        (self.button,) = widgets.button_row(
            self.window,
            theme,
            close=self.close,
            close_text=widgets.CLOSE if on_close is None else "Quit",
        )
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
