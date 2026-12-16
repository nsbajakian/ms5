"""The top bar: mine counter, timer, status message and Restart."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from game import Game, GameStatus

from .theme import Theme

MESSAGES = {
    GameStatus.READY: "Click anywhere to start",
    GameStatus.PLAYING: "",
    GameStatus.WON: "Solved!",
    GameStatus.LOST: "Boom.",
}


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
        tk.Label(
            frame,
            textvariable=self.text,
            bg=theme.background,
            fg=theme.text,
            font=("TkDefaultFont", 12),
        ).pack(side="left", padx=8, pady=4)
        # Shown only after a loss; packed and unpacked by ``show``.
        self.restart_button = tk.Button(frame, text="Restart", command=on_restart)

    def message(self, text: str) -> None:
        """Replace the bar's text, e.g. while background work runs.

        Args:
            text: Text to show.
        """
        self.text.set(text)

    def append(self, text: str) -> None:
        """Add text after the current status.

        Args:
            text: Text to add.
        """
        self.text.set(self.text.get() + text)

    def show(self, game: Game, now: float) -> None:
        """Show counters and status, and Restart only after a loss.

        Args:
            game: Current game.
            now: Current time in seconds.
        """
        seconds = int(game.elapsed(now))
        text = MESSAGES[game.status]
        self.text.set(f"Mines {game.mines_left:>3}   Time {seconds:>4}   {text}")
        lost = game.status is GameStatus.LOST
        if lost and not self.restart_button.winfo_ismapped():
            self.restart_button.pack(side="right", padx=8, pady=4)
        elif not lost and self.restart_button.winfo_ismapped():
            self.restart_button.pack_forget()
