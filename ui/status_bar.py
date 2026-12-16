"""The top bar: mine counter, timer, status message and Restart."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from .theme import Theme


class StatusBar:
    """Show the game's counters and offer Restart after a loss."""

    def __init__(
        self, parent: tk.Misc, theme: Theme, on_restart: Callable[[], None]
    ) -> None:
        """Create and pack the bar.

        Args:
            parent: Containing widget.
            theme: Colors.
            on_restart: Called when Restart is pressed.
        """
        self.text = tk.StringVar()
        frame = tk.Frame(parent, bg=theme.background)
        frame.pack(fill="x")
        self.frame = frame
        self.label = tk.Label(
            frame,
            textvariable=self.text,
            bg=theme.background,
            fg=theme.text,
            font=("TkDefaultFont", 12),
            justify="left",
            anchor="w",
            # Room for text wrapped onto two lines on narrow boards, kept
            # even when it fits on one so the window height never changes.
            height=2,
        )
        self.label.pack(side="left", padx=8, pady=4)
        # Shown only after a loss; packed and unpacked by ``show``.
        self.restart_button = tk.Button(frame, text="Restart", command=on_restart)
        self._width = 0
        # Tracked here because winfo_ismapped lags until Tk next idles.
        self._restart_shown = False

    def set_width(self, width: int) -> None:
        """Wrap the text to fit a width, so the bar never widens the window.

        Args:
            width: Width the bar may use, in pixels; normally the board's.
        """
        self._width = width
        self._wrap()

    def _wrap(self) -> None:
        # The label's outer padding and its own border and inner padding
        # (nonzero on Linux) on both sides, and the Restart button and its
        # padding when it is shown.
        label = self.label
        inset = sum(int(label.cget(o)) for o in ("bd", "padx", "highlightthickness"))
        space = self._width - 16 - 2 * inset
        if self._restart_shown:
            space -= self.restart_button.winfo_reqwidth() + 16
        self.label.configure(wraplength=max(space, 1))

    def message(self, text: str) -> None:
        """Replace the bar's text, e.g. while background work runs.

        Args:
            text: Text to show.
        """
        self.text.set(text)

    def show(self, text: str, lost: bool) -> None:
        """Show the status text, and Restart only after a loss.

        Args:
            text: Status line, from the session.
            lost: The game was lost: offer Restart.
        """
        self.text.set(text)
        if lost != self._restart_shown:
            if lost:
                self.restart_button.pack(side="right", padx=8, pady=4)
            else:
                self.restart_button.pack_forget()
            self._restart_shown = lost
            self._wrap()
