"""The explanation panel, the current highlight and auto-play.

What a hint or an auto step does, and what the panel says about it, is
decided by ``game.Session``; this module shows it and schedules
auto-play.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from analysis import Explanation
from game import Session, describe

from .theme import Theme

AUTOPLAY_DELAY_MS = 30  # About the key-repeat rate of a held-down A key.


class Assistant:
    """Own the explanation panel, the current highlight and auto-play.

    ``redraw`` is called with ``keep_highlight=True`` after each change, so
    the board shows the highlight.
    """

    def __init__(
        self,
        root: tk.Tk,
        theme: Theme,
        session: Session,
        redraw: Callable[[], None],
    ) -> None:
        """Create and pack the explanation panel.

        Args:
            root: Main window, for scheduling auto-play.
            theme: Colors.
            session: Runs the assists.
            redraw: Redraws the board, keeping the highlight.
        """
        self._root = root
        self._session = session
        self._redraw = redraw
        self.highlight: Explanation | None = None
        self.autoplay = False
        # width=1 keeps the panel from setting the window width: it fills
        # whatever width the board gives the window (its default of 80
        # characters made it wider than small boards).
        self.panel = tk.Text(
            root,
            width=1,
            height=4,
            wrap="word",
            bg=theme.hidden,
            fg=theme.text,
            relief="flat",
            highlightthickness=0,
            padx=6,
            pady=4,
        )
        self.panel.pack(fill="x", padx=8, pady=(0, 8))
        self.panel.configure(state="disabled")

    def say(self, text: str) -> None:
        """Show text in the explanation panel.

        Args:
            text: Text to show.
        """
        self.panel.configure(state="normal")
        self.panel.delete("1.0", "end")
        self.panel.insert("1.0", text)
        self.panel.configure(state="disabled")

    def show(self, item: Explanation) -> None:
        """Highlight and explain one deduction.

        Args:
            item: Explanation to show.
        """
        self.highlight = item
        self.say(describe(item))
        self._redraw()

    def show_hint(self) -> None:
        """Highlight and explain the next deduction."""
        hint = self._session.hint()
        if hint is not None:
            self.highlight = self._session.hint_highlight
            self._redraw()

    def auto_step(self) -> None:
        """Play the next deduction, stopping auto-play when none is left."""
        hint = self._session.auto_step()
        if hint is None or hint.explanation is None:
            self.autoplay = False
        if hint is not None:
            self.highlight = hint.explanation
            self._redraw()

    def toggle_autoplay(self) -> None:
        """Start or stop playing deductions automatically."""
        self.autoplay = not self.autoplay
        if self.autoplay:
            self._autoplay_tick()

    def _autoplay_tick(self) -> None:
        if not self.autoplay:
            return
        self.auto_step()
        if self.autoplay:
            self._root.after(AUTOPLAY_DELAY_MS, self._autoplay_tick)
