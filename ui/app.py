"""Tkinter front end: the main window, menus, input and background work.

All rules live in ``game``. Drawing is in ``board_view``, the top bar in
``status_bar``, hints and auto-play in ``assist``, the proof list in
``proof_window`` and save/open in ``files``; this module wires them up.
"""

from __future__ import annotations

import os
import sys
import time
import tkinter as tk
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any

from analysis import Explanation
from game import Game, GameStatus, StatsRecorder, level_for
from generator import Generator, Level
from solver import ProbabilityEngine, ProbabilityResult, ProbabilityStatus

from .assist import Assistant
from .board_view import CELL, BoardView
from .files import FileActions
from .proof_window import open_proof_window
from .stats_window import open_stats_window
from .status_bar import StatusBar
from .theme import Theme

__all__ = ["CELL", "App", "Theme", "default_workers", "run"]

MOD = "Command" if sys.platform == "darwin" else "Control"
MOD_LABEL = "Cmd" if sys.platform == "darwin" else "Ctrl"
POLL_MS = 30
TICK_MS = 200


class App:
    """Main window: board canvas, status bar and menus."""

    def __init__(
        self, theme: Theme | None = None, stats_path: Path | None = None
    ) -> None:
        """Build the window.

        Args:
            theme: Optional theme; defaults to the dark theme.
            stats_path: Statistics file; the per-user default (or
                ``MINESWEEPER4_STATS``) if omitted.
        """
        self.theme = theme or Theme()
        self.root = tk.Tk()
        self.root.title(self.theme.title)
        self.root.configure(bg=self.theme.background)
        self.root.resizable(False, False)
        self.executor = ThreadPoolExecutor(max_workers=1)
        # One shared generator; its worker processes warm up in the
        # background so the first board is not delayed by start-up.
        self.generator = Generator(workers=default_workers())
        self.executor.submit(self.generator.start)
        # Background work (first-click generation, loading). While it is
        # pending, input is ignored; ``_pending_done`` runs on completion.
        self.pending: Future[Any] | None = None
        self._pending_done: Callable[[Future[Any]], None] = lambda _f: None
        self.level = Level.INTERMEDIATE
        self.seed = 0
        # Per-level statistics; ``notice`` follows the status after a record.
        self.stats = StatsRecorder(stats_path)
        self.notice = ""

        # Packing order sets the layout: bar, board, explanation panel.
        self.status_bar = StatusBar(
            self.root, self.theme, lambda: self.new_game(self.level)
        )
        self.board_view = BoardView(self.root, self.theme)
        self.assist = Assistant(
            self.root,
            self.theme,
            lambda: self.game,
            lambda: self.draw(keep_highlight=True),
        )
        self.files = FileActions(
            self.root,
            self.generator,
            lambda: self.game,
            lambda: self.pending is not None,
            self._submit,
            self.assist.say,
            self._install_loaded,
        )
        self.canvas.bind("<Button-1>", self.on_left)
        right = "<Button-2>" if sys.platform == "darwin" else "<Button-3>"
        self.canvas.bind(right, self.on_right)
        self.canvas.bind("<Control-Button-1>", self.on_right)

        self.show_probability = tk.BooleanVar(value=False)
        self.engine = ProbabilityEngine()
        self._build_menu()
        self.new_game(self.level)
        self.root.after(TICK_MS, self._tick)

    # Widgets and state owned by components, exposed for callers and the
    # smoke test.

    @property
    def canvas(self) -> tk.Canvas:
        """Return the board canvas.

        Returns:
            Canvas.
        """
        return self.board_view.canvas

    @property
    def explanation(self) -> tk.Text:
        """Return the explanation panel.

        Returns:
            Text widget.
        """
        return self.assist.panel

    @property
    def restart_button(self) -> tk.Button:
        """Return the Restart button.

        Returns:
            Button, packed only after a loss.
        """
        return self.status_bar.restart_button

    @property
    def status(self) -> tk.StringVar:
        """Return the status-bar text variable.

        Returns:
            String variable.
        """
        return self.status_bar.text

    @property
    def highlight(self) -> Explanation | None:
        """Return the deduction currently outlined on the board.

        Returns:
            Explanation or None.
        """
        return self.assist.highlight

    @highlight.setter
    def highlight(self, item: Explanation | None) -> None:
        """Set the deduction to outline."""
        self.assist.highlight = item

    @property
    def autoplay(self) -> bool:
        """Return whether auto-play is running.

        Returns:
            True while auto-play runs.
        """
        return self.assist.autoplay

    @autoplay.setter
    def autoplay(self, running: bool) -> None:
        """Start or stop auto-play without scheduling a step."""
        self.assist.autoplay = running

    def _build_menu(self) -> None:
        menubar = tk.Menu(self.root)
        game_menu = tk.Menu(menubar, tearoff=False)
        for level in Level:
            game_menu.add_command(
                label=f"New {level.value.title()}",
                command=partial(self.new_game, level),
            )
        game_menu.add_separator()
        game_menu.add_command(
            label="Save…", accelerator=f"{MOD_LABEL}+S", command=self.save_dialog
        )
        game_menu.add_command(
            label="Open…", accelerator=f"{MOD_LABEL}+O", command=self.open_dialog
        )
        game_menu.add_command(label="Statistics…", command=self.show_stats)
        game_menu.add_separator()
        game_menu.add_command(label="Quit", command=self.root.destroy)
        menubar.add_cascade(label="Game", menu=game_menu)
        assist = tk.Menu(menubar, tearoff=False)
        assist.add_checkbutton(
            label="Probability overlay (P)",
            variable=self.show_probability,
            command=self.draw,
        )
        assist.add_separator()
        assist.add_command(label="Hint (H)", command=self.show_hint)
        assist.add_command(label="Auto step (A)", command=self.auto_step)
        assist.add_command(label="Auto play (Shift+A)", command=self.toggle_autoplay)
        assist.add_command(label="Show proof…", command=self.show_proof)
        menubar.add_cascade(label="Assist", menu=assist)
        self.root.bind("<h>", lambda _e: self.show_hint())
        self.root.bind("<a>", lambda _e: self.auto_step())
        self.root.bind("<A>", lambda _e: self.toggle_autoplay())
        self.root.config(menu=menubar)
        self.root.bind("<p>", lambda _e: self._toggle(self.show_probability))
        self.root.bind("<F2>", lambda _e: self.new_game(self.level))
        self.root.bind(f"<{MOD}-s>", lambda _e: self.save_dialog())
        self.root.bind(f"<{MOD}-o>", lambda _e: self.open_dialog())

    # Assist and file actions, kept on App as the public surface.

    def say(self, text: str) -> None:
        """Show text in the explanation panel.

        Args:
            text: Text to show.
        """
        self.assist.say(text)

    def show_hint(self) -> None:
        """Highlight and explain the next deduction."""
        self.stats.mark_assisted()
        self.assist.show_hint()

    def auto_step(self) -> None:
        """Play the next deduction."""
        self.stats.mark_assisted()
        self.assist.auto_step()

    def toggle_autoplay(self) -> None:
        """Start or stop playing deductions automatically."""
        self.stats.mark_assisted()
        self.assist.toggle_autoplay()

    def show_stats(self, confirm: Callable[[str], bool] | None = None) -> tk.Toplevel:
        """Open the statistics window.

        Args:
            confirm: Answers Reset's confirmation; a dialog if omitted.

        Returns:
            The window.
        """
        if confirm is None:
            return open_stats_window(
                self.root, self.theme, self.stats.stats, self.stats.reset
            )
        return open_stats_window(
            self.root, self.theme, self.stats.stats, self.stats.reset, confirm
        )

    def show_proof(self) -> None:
        """Open a window listing the published proof, step by step."""
        generated = self.game.generated
        if generated is None:
            self.say("Start a game first: the board is generated on the first click.")
            return
        self.stats.mark_assisted()
        open_proof_window(
            self.root, self.theme, self.game.grid, generated.proof, self.assist.show
        )

    def save_dialog(self) -> None:
        """Ask for a file name and save the game there."""
        self.files.save_dialog()

    def save_to(self, path: Path | None) -> bool:
        """Save the game, reporting problems in the explanation panel.

        Args:
            path: Destination file; None only checks that saving is
                possible.

        Returns:
            True when the game was written.
        """
        return self.files.save_to(path)

    def open_dialog(self) -> None:
        """Ask for a save file and load it."""
        self.files.open_dialog()

    def load_from(self, path: Path) -> None:
        """Load a saved game in the background.

        Args:
            path: Save file.
        """
        self.files.load_from(path)

    def _toggle(self, variable: tk.BooleanVar) -> None:
        variable.set(not variable.get())
        self.draw()

    def probabilities(self) -> ProbabilityResult | None:
        """Analyze the player's view when the overlay is on.

        Returns:
            Probability result, or None when the overlay is off or the
            game is not in progress.
        """
        if (
            not self.show_probability.get()
            or self.game.status is not GameStatus.PLAYING
        ):
            return None
        self.stats.mark_assisted()
        return self.engine.analyze(self.game.knowledge())

    # Games and background work.

    def _install(self, game: Game, level: Level | None, loaded: bool = False) -> None:
        # ``level`` is None for custom-size boards, which are not recorded.
        self.stats.start(game, level, assisted=loaded)
        self.notice = ""
        self.game = game
        self.autoplay = False
        self.board_view.resize(game.grid)
        self.draw()

    def _install_loaded(self, game: Game) -> None:
        assert game.generated is not None
        level = level_for(game.generated.request)
        self.level = level or self.level
        self._install(game, level, loaded=True)

    def _submit(
        self,
        work: Callable[[], Any],
        message: str,
        done: Callable[[Future[Any]], None],
    ) -> None:
        self.pending = self.executor.submit(work)
        self._pending_done = done
        self.status_bar.message(message)
        self.root.after(POLL_MS, self._poll)

    def _poll(self) -> None:
        if self.pending is None:
            return
        if not self.pending.done():
            self.root.after(POLL_MS, self._poll)
            return
        future, self.pending = self.pending, None
        self._pending_done(future)
        self.draw(keep_highlight=True)

    def new_game(self, level: Level) -> None:
        """Start a fresh game.

        Ignored while background work is pending.

        Args:
            level: Difficulty level.
        """
        if self.pending is not None:
            return
        self.level = level
        self.seed = time.time_ns()
        self._install(
            Game.for_level(level, seed=self.seed, generator=self.generator), level
        )

    # Input.

    def cell_at(self, event: tk.Event[tk.Canvas]) -> int | None:
        """Map a mouse event to a cell.

        Args:
            event: Mouse event.

        Returns:
            Cell id, or None outside the grid.
        """
        return self.board_view.cell_at(event.x, event.y, self.game.grid)

    def on_left(self, event: tk.Event[tk.Canvas]) -> None:
        """Reveal a cell, or chord an opened number.

        Args:
            event: Mouse event.
        """
        cell = self.cell_at(event)
        if cell is None or self.pending is not None:
            return
        now = time.monotonic()
        if cell in self.game.revealed:
            self.game.chord(cell, now)
        elif self.game.status is GameStatus.READY:
            self._submit(
                partial(self.game.reveal, cell, now),
                "Generating a no-guess board…",
                lambda future: future.result(),
            )
            return
        else:
            self.game.reveal(cell, now)
        self.draw()

    def on_right(self, event: tk.Event[tk.Canvas]) -> None:
        """Toggle a flag.

        Args:
            event: Mouse event.
        """
        cell = self.cell_at(event)
        if cell is not None and self.pending is None:
            self.game.toggle_flag(cell)
            self.draw()

    # Drawing.

    def _tick(self) -> None:
        if self.pending is None:
            self.status_bar.show(self.game, time.monotonic())
            self.status_bar.append(self.notice)
        self.root.after(TICK_MS, self._tick)

    def draw(self, keep_highlight: bool = False) -> None:
        """Redraw the board and the status bar.

        Args:
            keep_highlight: Keep the current hint highlight; any other
                redraw follows a move and clears it.
        """
        if not keep_highlight:
            self.highlight = None
        odds = self.probabilities()
        self.board_view.draw(self.game, odds, self.highlight)
        now = time.monotonic()
        record = self.stats.update(now)
        if record is not None and record.new_best:
            self.notice = f"  New best time! {record.seconds:.1f} s"
        self.status_bar.show(self.game, now)
        self.status_bar.append(self.notice)
        if odds is not None and odds.status is not ProbabilityStatus.EXACT:
            self.status_bar.append("  (probabilities unavailable)")

    def run(self) -> None:
        """Enter the Tk main loop."""
        self.root.mainloop()
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.generator.close()


def default_workers() -> int:
    """Pick the generator's worker count for this machine.

    Returns:
        Up to 4 workers, leaving one core for the UI; at least 1.
    """
    return max(1, min(4, (os.cpu_count() or 1) - 1))


def run() -> None:
    """Launch the application."""
    App().run()
