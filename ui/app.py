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
from collections.abc import Callable, Sequence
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
from .darkmode import enable_dark_title_bar
from .files import FileActions
from .proof_graph import ProofGraphWindow
from .proof_window import open_proof_window
from .replay_window import ReplayWindow
from .scaling import (
    DEFAULT_ZOOM,
    ZOOM_LEVELS,
    cell_size,
    dpi_factor,
    enable_dpi_awareness,
    fit_cell,
)
from .stats_window import open_stats_window
from .status_bar import StatusBar
from .theme import Theme

__all__ = ["CELL", "App", "Theme", "default_workers", "run"]

REPLAY_LABEL = "Replay analysis…"
MOD = "Command" if sys.platform == "darwin" else "Control"
MOD_LABEL = "Cmd" if sys.platform == "darwin" else "Ctrl"
POLL_MS = 30
TICK_MS = 200
# Arrow keys move the keyboard cursor; WASD and HJKL would clash with the
# A (auto step) and H (hint) shortcuts.
CURSOR_KEYS = {"Left": (-1, 0), "Right": (1, 0), "Up": (0, -1), "Down": (0, 1)}

MenuCommand = Callable[..., object]
MenuItem = tuple[str, MenuCommand | None]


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
        enable_dpi_awareness()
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
        self.dpi = dpi_factor(self.root)
        self.zoom_index = DEFAULT_ZOOM
        self._pointer_cell: int | None = None
        # Per-level statistics; ``notice`` follows the status after a record.
        self.stats = StatsRecorder(stats_path)
        self.notice = ""

        # Packing order sets the layout: bar, board, explanation panel.
        self.status_bar = StatusBar(
            self.root, self.theme, lambda: self.new_game(self.level)
        )
        self.board_view = BoardView(
            self.root, self.theme, cell_size(self.dpi, self.zoom_index)
        )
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
        self.canvas.bind("<Motion>", self.on_motion)
        
        enable_dark_title_bar(self.root)

        self.show_probability = tk.BooleanVar(value=False)
        self.engine = ProbabilityEngine()
        self._odds_cache: tuple[tuple[Game, int], ProbabilityResult] | None = None

        self.toolbar: tk.Frame | None = None
        self._menu_click_binding: str | None = None
        self._active_menu: tk.TopLevel | None = None
        self._build_toolbar()

        # Every way out (window close button, Game > Quit, and on macOS
        # Cmd+Q / the app menu's Quit, which go through Tcl's exit and
        # would skip run()'s cleanup) closes the worker pool first.
        self._closed = False
        self.root.protocol("WM_DELETE_WINDOW", self.shutdown)
        if sys.platform == "darwin":
            self.root.createcommand("tk::mac::Quit", self.shutdown)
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

    def _build_toolbar(self) -> None:
        """Create a custom dark menu bar."""
        bar = tk.Frame(
            self.root,
            bg="#202020",
            height=28,
            bd=0,
            highlightthickness=0,
        )
        bar.pack(fill="x", side="top", before=status_bar.restart_button.master)
        self.toolbar = bar

        def make_button(text: str, items: Sequence[MenuItem]) -> None:
            button = tk.Button(
                bar,
                text=text,
                bg="#202020",
                fg="#FFFFFF",
                activebackground="#303030",
                activeforeground="#ffffff",
                relief="flat",
                borderwidth=0,
                padx=10,
                pady=4,
                highlightthickness=0,
            )

            def open_menu(
                button: tk.Button = button, items: Sequence[MenuItem] = items
            ) -> None:
                self._show_popup_menu(button, items)

            button.configure(command=open_menu)
            button.pack(side="left")

        game_items = [
            ("New Beginner", lambda: self.new_game(Level.BEGINNER)),
            ("New Intermediate", lambda: self.new_game(Level.INTERMEDIATE)),
            ("New Advanced", lambda: self.new_game(Level.ADVANCED)),
            ("New Expert", lambda: self.new_game(Level.EXPERT)),
            ("New Master", lambda: self.new_game(Level.MASTER)),
            ("---", None),
            ("Save...", self.save_dialog),
            ("Open...", self.open_dialog),
            ("Statistics...", self.show_stats),
            ("---", None),
            ("Quit", self.shutdown),
        ]

        assist_items = [
            ("Probability overlay (P)", lambda: self._toggle(self.show_probability)),
            ("---", None),
            ("Hint (H)", self.show_hint),
            ("Auto Step (A)", self.auto_step),
            ("Auto play (Shift+A)", self.toggle_autoplay),
            ("Show proof...", self.show_proof),
            ("Proof graph...", self.show_proof_graph),
        ]

        view_items = [
            ("Zoom In", self.zoom_in),
            ("Zoom Out", self.zoom_out),
            ("Actual Size", self.reset_zoom),
        ]

        make_button("Game", game_items)
        make_button("Assist", assist_items)
        make_button("View", view_items)

        for key in ("plus", "equal"):
            self.root.bind(f"<{MOD}-{key}>", lambda _e: self.zoom_in())

        self.root.bind(f"<{MOD}-minus>", lambda _e: self.zoom_out())
        self.root.bind(f"<{MOD}-Key-0>", lambda _e: self.reset_zoom())
        #
        # Keep all existing keyboard shortcuts
        #

        for key, (dx, dy) in CURSOR_KEYS.items():
            self.root.bind(f"<{key}>", partial(self._on_cursor_key, dx, dy))

        for key in ("space", "Return"):
            self.root.bind(f"<{key}>", lambda _e: self.activate_cursor())

        self.root.bind("<f>", lambda _e: self.flag_cursor())
        self.root.bind("<h>", lambda _e: self.show_hint())
        self.root.bind("<a>", lambda _e: self.auto_step())
        self.root.bind("<A>", lambda _e: self.toggle_autoplay())
        self.root.bind("<p>", lambda _e: self._toggle(self.show_probability))
        self.root.bind("<F2>", lambda _e: self.new_game(self.level))
        self.root.bind(f"<{MOD}-s>", lambda _e: self.save_dialog())
        self.root.bind(f"<{MOD}-o>", lambda _e: self.open_dialog())

    def _close_menu(self) -> None:
        if self._active_menu is not None:
            try:
                self._active_menu.destroy()
            except tk.TclError:
                pass
            self._active_menu = None

    def _show_popup_menu(self, anchor: tk.Widget, items: Sequence[MenuItem]) -> None:
        self._close_menu()

        popup = tk.Toplevel(self.root)
        popup.overrideredirect(True)
        # popup.transient(self.root)
        popup.configure(bg="#2B2B2B")
        self._active_menu = popup

        x = anchor.winfo_rootx()
        y = anchor.winfo_rooty() + anchor.winfo_height()

        popup.geometry(f"+{x}+{y}")

        popup.lift()
        popup.attributes("-topmost", True)
        popup.after(10, lambda: popup.attributes("-topmost", False))

        popup.focus_force()
        popup.bind("<FocusOut>", lambda _e: self._close_menu())

        outer = tk.Frame(
            popup,
            bg="#4A4A4A",
            bd=0,
            highlightthickness=0,
        )
        outer.pack(fill="both", expand=True)

        inner = tk.Frame(outer, bg="#2B2B2B", bd=0, highlightthickness=0)
        inner.pack(
            fill="both",
            expand=True,
            padx=1,
            pady=1,
        )
        for text, command in items:
            if text == "---":
                tk.frame(
                    inner,
                    bg="#404040",
                    height=1,
                ).pack(fill="x", padx=8, pady=2)
                continue
            btn = tk.Button(
                inner,
                text=text,
                anchor="w",
                bg="#2b2b2b",
                fg="#ffffff",
                activebackground="#404040",
                activeforeground="#ffffff",
                relief="flat",
                borderwidth=0,
                highlightthickness=0,           
                padx=10,
                pady=2,
            )

            if command is not None:

                def invoke(func: MenuCommand = command) -> None:
                    self._close_menu()
                    func()

                button.configure(command=invoke)

            btn.pack(fill="x")

        popup.bind("<Escape>", lambda _e: self._close_menu())
        popup.update_idletasks()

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
        game_menu.add_command(label="Quit", command=self.shutdown)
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
        assist.add_command(label="Proof graph…", command=self.show_proof_graph)
        # Enabled only once the game is over, so it cannot give hints.
        assist.add_command(
            label=REPLAY_LABEL, command=self.show_replay, state="disabled"
        )
        self._assist_menu = assist
        menubar.add_cascade(label="Assist", menu=assist)
        view = tk.Menu(menubar, tearoff=False)
        view.add_command(
            label="Zoom In", accelerator=f"{MOD_LABEL}++", command=self.zoom_in
        )
        view.add_command(
            label="Zoom Out", accelerator=f"{MOD_LABEL}+-", command=self.zoom_out
        )
        view.add_command(
            label="Actual Size", accelerator=f"{MOD_LABEL}+0", command=self.reset_zoom
        )
        menubar.add_cascade(label="View", menu=view)
        for key in ("plus", "equal"):
            self.root.bind(f"<{MOD}-{key}>", lambda _e: self.zoom_in())
        self.root.bind(f"<{MOD}-minus>", lambda _e: self.zoom_out())
        self.root.bind(f"<{MOD}-Key-0>", lambda _e: self.reset_zoom())
        for key, (dx, dy) in CURSOR_KEYS.items():
            self.root.bind(f"<{key}>", partial(self._on_cursor_key, dx, dy))
        for key in ("space", "Return"):
            self.root.bind(f"<{key}>", lambda _e: self.activate_cursor())
        self.root.bind("<f>", lambda _e: self.flag_cursor())
        self.root.bind("<h>", lambda _e: self.show_hint())
        self.root.bind("<a>", lambda _e: self.auto_step())
        self.root.bind("<A>", lambda _e: self.toggle_autoplay())
        # self.root.config(menu=menubar)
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

    def show_proof_graph(self) -> ProofGraphWindow | None:
        """Open a window drawing the published proof as a dependency graph.

        Returns:
            The graph window, or None before the first click.
        """
        generated = self.game.generated
        if generated is None:
            self.say("Start a game first: the board is generated on the first click.")
            return None
        return ProofGraphWindow(
            self.root, self.theme, self.game.grid, generated.proof, self.assist.show
        )

    def show_replay(self) -> ReplayWindow | None:
        """Open the replay analysis of the finished game.

        Refused while the game is in progress, because the analysis would
        give away the solution.

        Returns:
            The replay window, or None when replay is not available.
        """
        if not self.game.finished:
            self.say(
                "Replay analysis opens when the game is over: "
                "before that it would give away the solution."
            )
            return None
        if not self.game.replayable:
            self.say(
                "This game has no recorded moves to replay: "
                "it was loaded from a save made before moves were kept."
            )
            return None
        return ReplayWindow(self.root, self.theme, self.game, self.board_view.cell_size)

    def _sync_replay_menu(self) -> None:
        ready = self.game.finished and self.game.replayable
        self._assist_menu.entryconfigure(
            REPLAY_LABEL, state="normal" if ready else "disabled"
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
        # The player's view only changes when cells open, so one analysis
        # serves every redraw until then.
        key = (self.game, len(self.game.revealed))
        if self._odds_cache is None or self._odds_cache[0] != key:
            self._odds_cache = (key, self.engine.analyze(self.game.knowledge()))
        return self._odds_cache[1]

    # Games and background work.

    def _install(self, game: Game, level: Level | None, loaded: bool = False) -> None:
        # ``level`` is None for custom-size boards, which are not recorded.
        self.stats.start(game, level, assisted=loaded)
        self.notice = ""
        self.game = game
        self.autoplay = False
        self.board_view.cursor = None
        self._fit_board()
        self.draw()

    # Scaling and zoom.

    def _fit_board(self) -> None:
        grid = self.game.grid
        screen = (self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        wanted = cell_size(self.dpi, self.zoom_index)
        size = fit_cell(wanted, grid.width, grid.height, screen)
        self.board_view.set_cell_size(size, grid)

    def set_zoom(self, index: int) -> None:
        """Set the zoom level and redraw.

        Args:
            index: Index into the zoom levels; clamped to the valid range.
        """
        self.zoom_index = max(0, min(index, len(ZOOM_LEVELS) - 1))
        self._fit_board()
        self.draw(keep_highlight=True)

    def zoom_in(self) -> None:
        """Make cells bigger, up to the largest zoom level."""
        self.set_zoom(self.zoom_index + 1)

    def zoom_out(self) -> None:
        """Make cells smaller, down to the smallest zoom level."""
        self.set_zoom(self.zoom_index - 1)

    def reset_zoom(self) -> None:
        """Return to 100% zoom."""
        self.set_zoom(DEFAULT_ZOOM)

    def refresh_scaling(self) -> None:
        """Re-read the screen's DPI (``tk scaling``) and resize the board."""
        self.dpi = dpi_factor(self.root)
        self.set_zoom(self.zoom_index)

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
        self._hide_cursor()
        cell = self.cell_at(event)
        if cell is not None:
            self.open_cell(cell)

    def open_cell(self, cell: int) -> None:
        """Reveal a cell, or chord it when it is an opened number.

        Ignored while background work is pending.

        Args:
            cell: Cell id.
        """
        if self.pending is not None:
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
        self._hide_cursor()
        cell = self.cell_at(event)
        if cell is not None:
            self.flag_cell(cell)

    def flag_cell(self, cell: int) -> None:
        """Toggle a flag, unless background work is pending.

        Args:
            cell: Cell id.
        """
        if self.pending is None:
            self.game.toggle_flag(cell)
            self.draw()

    def on_motion(self, event: tk.Event[tk.Canvas]) -> None:
        """Remember the cell under the pointer and hide the keyboard cursor.

        Args:
            event: Mouse event.
        """
        self._pointer_cell = self.cell_at(event)
        self._hide_cursor()

    # Keyboard play.

    @property
    def cursor(self) -> int | None:
        """Return the keyboard cursor's cell.

        Returns:
            Cell id, or None while the cursor is hidden.
        """
        return self.board_view.cursor

    def _on_cursor_key(self, dx: int, dy: int, _event: object) -> None:
        self.move_cursor(dx, dy)

    def move_cursor(self, dx: int, dy: int) -> None:
        """Move the keyboard cursor, showing it first if hidden.

        The first press shows the cursor under the pointer, or in the
        middle of the board, without moving it.

        Args:
            dx: Columns to move (negative is left).
            dy: Rows to move (negative is up).
        """
        grid = self.game.grid
        current = self.board_view.cursor
        if current is None:
            if self._pointer_cell is not None and self._pointer_cell < grid.size:
                start = self._pointer_cell
            else:
                start = grid.cell(grid.width // 2, grid.height // 2)
            self.board_view.cursor = start
        else:
            x, y = grid.coords(current)
            x = max(0, min(grid.width - 1, x + dx))
            y = max(0, min(grid.height - 1, y + dy))
            self.board_view.cursor = grid.cell(x, y)
        self.board_view.draw_cursor(grid)

    def activate_cursor(self) -> None:
        """Open or chord the cell under the keyboard cursor."""
        if self.board_view.cursor is not None:
            self.open_cell(self.board_view.cursor)

    def flag_cursor(self) -> None:
        """Flag or unflag the cell under the keyboard cursor."""
        if self.board_view.cursor is not None:
            self.flag_cell(self.board_view.cursor)

    def _hide_cursor(self) -> None:
        if self.board_view.cursor is not None:
            self.board_view.cursor = None
            self.board_view.draw_cursor(self.game.grid)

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
        self._sync_replay_menu()
        if odds is not None and odds.status is not ProbabilityStatus.EXACT:
            self.status_bar.append("  (probabilities unavailable)")

    def shutdown(self) -> None:
        """Stop background work, close the worker pool and the window.

        Safe to call more than once.
        """
        if self._closed:
            return
        self._closed = True
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.generator.close()
        self.root.destroy()

    def run(self) -> None:
        """Enter the Tk main loop, shutting down cleanly however it ends."""
        try:
            self.root.mainloop()
        finally:
            if not self._closed:
                self._closed = True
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
