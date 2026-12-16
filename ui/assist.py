"""Hints, auto-play and the explanation panel."""

from __future__ import annotations

import time
import tkinter as tk
from collections.abc import Callable

from analysis import Explanation, cell_name
from game import Game, GameStatus

from .theme import Theme

AUTOPLAY_DELAY_MS = 30  # About the key-repeat rate of a held-down A key.


def describe(item: Explanation) -> str:
    """Format an explanation for the panel.

    Args:
        item: Explanation.

    Returns:
        ``"Rule: text"``.
    """
    return f"{item.rule.value}: {item.text}"


class Assistant:
    """Own the explanation panel, the current highlight and auto-play.

    ``redraw`` is called with ``keep_highlight=True`` after each change, so
    the board shows the highlight.
    """

    def __init__(
        self,
        root: tk.Tk,
        theme: Theme,
        game: Callable[[], Game],
        redraw: Callable[[], None],
    ) -> None:
        """Create and pack the explanation panel.

        Args:
            root: Main window, for scheduling auto-play.
            theme: Colors.
            game: Returns the current game.
            redraw: Redraws the board, keeping the highlight.
        """
        self._root = root
        self._game = game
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
        game = self._game()
        hint = game.hint()
        self.highlight = hint.explanation
        if hint.explanation is None:
            self.say("No hint available." if not game.finished else "")
        else:
            warning = ""
            if hint.wrong_flags:
                names = ", ".join(
                    cell_name(game.grid, c) for c in sorted(hint.wrong_flags)
                )
                warning = f"\nCareful: the flag on {names} is wrong."
            self.say(describe(hint.explanation) + warning)
        self._redraw()

    def auto_step(self) -> None:
        """Play the next deduction."""
        game = self._game()
        if game.status is not GameStatus.PLAYING:
            self.autoplay = False
            return
        hint = game.auto_step(time.monotonic())
        self.highlight = hint.explanation
        if hint.explanation is not None:
            self.say(describe(hint.explanation))
        else:
            self.autoplay = False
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
