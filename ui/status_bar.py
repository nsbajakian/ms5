"""The top bar: mine counter, timer, status message, Pause, Undo and Restart."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from .theme import Theme


class StatusBar:
    """Show the counters, Pause during play, and Restart and Undo after a loss."""

    def __init__(
        self,
        parent: tk.Misc,
        theme: Theme,
        on_restart: Callable[[], None],
        on_undo: Callable[[], None],
        on_pause: Callable[[], None],
    ) -> None:
        """Create and pack the bar.

        Args:
            parent: Containing widget.
            theme: Colors.
            on_restart: Called when Restart is pressed.
            on_undo: Called when Undo is pressed.
            on_pause: Called when Pause (or Resume) is pressed.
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
        # Shown only during play (Pause) or after a loss (Restart, Undo);
        # packed and unpacked by ``show``. Stacked,
        # so offering Undo takes no width from the text and, with no padding
        # of their own, no more height than the bar already has.
        self._actions = tk.Frame(frame, bg=theme.background)
        self.restart_button = tk.Button(
            self._actions, text="Restart", command=on_restart, pady=0
        )
        self.undo_button = tk.Button(
            self._actions, text="Undo", command=on_undo, pady=0
        )
        self.pause_button = tk.Button(
            self._actions, text="Pause", command=on_pause, pady=0, width=6
        )
        self._width = 0
        # Tracked here because winfo_ismapped lags until Tk next idles.
        self._shown: tuple[tk.Button, ...] = ()

    def set_width(self, width: int) -> None:
        """Wrap the text to fit a width, so the bar never widens the window.

        Args:
            width: Width the bar may use, in pixels; normally the board's.
        """
        self._width = width
        self._wrap()

    def _wrap(self) -> None:
        # The label's outer padding and its own border and inner padding
        # (nonzero on Linux) on both sides, and the widest shown button and
        # its padding.
        label = self.label
        inset = sum(int(label.cget(o)) for o in ("bd", "padx", "highlightthickness"))
        space = self._width - 16 - 2 * inset
        if self._shown:
            space -= max(button.winfo_reqwidth() for button in self._shown) + 8
        self.label.configure(wraplength=max(space, 1))

    def message(self, text: str) -> None:
        """Replace the bar's text, e.g. while background work runs.

        Args:
            text: Text to show.
        """
        self.text.set(text)

    def show(
        self, text: str, lost: bool, undo: bool = False, pause: str | None = None
    ) -> None:
        """Show the status text, and the buttons that apply now.

        Args:
            text: Status line, from the session.
            lost: The game was lost: offer Restart.
            undo: The losing move can be taken back: offer Undo.
            pause: The Pause button's text (``Pause`` or ``Resume``), or
                None to hide it.
        """
        self.text.set(text)
        wanted: tuple[tk.Button, ...] = (self.restart_button,) if lost else ()
        if undo:
            wanted += (self.undo_button,)
        if pause is not None:
            self.pause_button.configure(text=pause)
            wanted += (self.pause_button,)
        if wanted != self._shown:
            for button in self._shown:
                button.pack_forget()
            for button in wanted:
                button.pack(fill="x")
            if wanted:
                self._actions.pack(side="right", padx=(0, 8))
            else:
                self._actions.pack_forget()
            self._shown = wanted
            self._wrap()
