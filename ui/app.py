"""Tkinter front end. All rules live in ``game``; this module only draws
and forwards input."""

from __future__ import annotations

import sys
import time
import tkinter as tk
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial

from game import Game, GameStatus
from generator import Level
from solver import ProbabilityEngine, ProbabilityResult, ProbabilityStatus

CELL = 28
NUMBER_COLORS = {
    1: "#6CA6FF",
    2: "#6FCF7F",
    3: "#FF7A7A",
    4: "#B48CFF",
    5: "#FFB347",
    6: "#4FD1C5",
    7: "#E6E6E6",
    8: "#A0A0A0",
}


@dataclass(frozen=True, slots=True)
class Theme:
    """Window title and colours."""

    title: str = "Minesweeper"
    background: str = "#101114"
    hidden: str = "#1A1D22"
    opened: str = "#262A31"
    outline: str = "#333840"
    text: str = "#E6E6E6"
    flag: str = "#FFB347"
    mine: str = "#FF5C5C"


class App:
    """Main window: board canvas, status bar and menus."""

    def __init__(self, theme: Theme | None = None) -> None:
        """Build the window.

        Args:
            theme: Optional theme; defaults to the dark theme.
        """
        self.theme = theme or Theme()
        self.root = tk.Tk()
        self.root.title(self.theme.title)
        self.root.configure(bg=self.theme.background)
        self.root.resizable(False, False)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.pending: Future[frozenset[int]] | None = None
        self.level = Level.INTERMEDIATE
        self.seed = 0

        self.status = tk.StringVar()
        bar = tk.Frame(self.root, bg=self.theme.background)
        bar.pack(fill="x")
        tk.Label(
            bar,
            textvariable=self.status,
            bg=self.theme.background,
            fg=self.theme.text,
            font=("TkDefaultFont", 12),
        ).pack(side="left", padx=8, pady=4)
        self.canvas = tk.Canvas(
            self.root, bg=self.theme.background, highlightthickness=0
        )
        self.canvas.pack(padx=8, pady=(0, 8))
        self.canvas.bind("<Button-1>", self.on_left)
        right = "<Button-2>" if sys.platform == "darwin" else "<Button-3>"
        self.canvas.bind(right, self.on_right)
        self.canvas.bind("<Control-Button-1>", self.on_right)

        self.show_probability = tk.BooleanVar(value=False)
        self.engine = ProbabilityEngine()
        self._build_menu()
        self.new_game(self.level)
        self.root.after(200, self._tick)

    def _build_menu(self) -> None:
        menubar = tk.Menu(self.root)
        game_menu = tk.Menu(menubar, tearoff=False)
        for level in Level:
            game_menu.add_command(
                label=f"New {level.value.title()}",
                command=partial(self.new_game, level),
            )
        game_menu.add_separator()
        game_menu.add_command(label="Quit", command=self.root.destroy)
        menubar.add_cascade(label="Game", menu=game_menu)
        assist = tk.Menu(menubar, tearoff=False)
        assist.add_checkbutton(
            label="Probability overlay (P)",
            variable=self.show_probability,
            command=self.draw,
        )
        menubar.add_cascade(label="Assist", menu=assist)
        self.root.config(menu=menubar)
        self.root.bind("<p>", lambda _e: self._toggle(self.show_probability))
        self.root.bind("<F2>", lambda _e: self.new_game(self.level))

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
        return self.engine.analyze(self.game.knowledge())

    def new_game(self, level: Level) -> None:
        """Start a fresh game.

        Args:
            level: Difficulty level.
        """
        self.level = level
        self.seed = time.time_ns()
        self.game = Game.for_level(level, seed=self.seed)
        grid = self.game.grid
        self.canvas.configure(width=grid.width * CELL, height=grid.height * CELL)
        self.draw()

    def cell_at(self, event: tk.Event[tk.Canvas]) -> int | None:
        """Map a mouse event to a cell.

        Args:
            event: Mouse event.

        Returns:
            Cell id, or None outside the grid.
        """
        x, y = event.x // CELL, event.y // CELL
        grid = self.game.grid
        return grid.cell(x, y) if grid.contains(x, y) else None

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
            self.pending = self.executor.submit(self.game.reveal, cell, now)
            self.status.set("Generating a no-guess board…")
            self.root.after(30, self._poll)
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

    def _poll(self) -> None:
        if self.pending is None:
            return
        if not self.pending.done():
            self.root.after(30, self._poll)
            return
        self.pending.result()
        self.pending = None
        self.draw()

    def _tick(self) -> None:
        if self.pending is None:
            self._update_status()
        self.root.after(200, self._tick)

    def _update_status(self) -> None:
        game = self.game
        seconds = int(game.elapsed(time.monotonic()))
        text = {
            GameStatus.READY: "Click anywhere to start",
            GameStatus.PLAYING: "",
            GameStatus.WON: "Solved!",
            GameStatus.LOST: "Boom. F2 for a new game",
        }[game.status]
        self.status.set(f"Mines {game.mines_left:>3}   Time {seconds:>4}   {text}")

    def draw(self) -> None:
        """Redraw the whole board."""
        theme, game, canvas = self.theme, self.game, self.canvas
        canvas.delete("all")
        board = game.board
        show_mines = game.finished and board is not None
        odds = self.probabilities()
        exact = odds is not None and odds.status is ProbabilityStatus.EXACT
        for cell in game.grid.cells():
            x, y = game.grid.coords(cell)
            x1, y1 = x * CELL, y * CELL
            opened = cell in game.revealed
            fill = theme.opened if opened else theme.hidden
            if cell == game.exploded:
                fill = theme.mine
            canvas.create_rectangle(
                x1, y1, x1 + CELL, y1 + CELL, fill=fill, outline=theme.outline
            )
            center = (x1 + CELL // 2, y1 + CELL // 2)
            if cell in game.flags:
                canvas.create_text(*center, text="⚑", fill=theme.flag)
            elif show_mines and board is not None and board.is_mine(cell):
                canvas.create_text(*center, text="●", fill=theme.text)
            elif opened and game.revealed[cell]:
                clue = game.revealed[cell]
                canvas.create_text(
                    *center,
                    text=str(clue),
                    fill=NUMBER_COLORS[clue],
                    font=("TkDefaultFont", 13, "bold"),
                )
            elif exact and odds is not None and cell in odds.mine_probability:
                p = odds.probability(cell)
                canvas.create_text(
                    *center,
                    text=f"{round(p * 100)}",
                    fill=_risk_color(p),
                    font=("TkDefaultFont", 9),
                )
        self._update_status()
        if odds is not None and not exact:
            self.status.set(self.status.get() + "  (probabilities unavailable)")

    def run(self) -> None:
        """Enter the Tk main loop."""
        self.root.mainloop()
        self.executor.shutdown(wait=False, cancel_futures=True)


def _risk_color(probability: float) -> str:
    """Blend from green (safe) to red (mine)."""
    red = int(80 + 175 * probability)
    green = int(80 + 175 * (1 - probability))
    return f"#{red:02X}{green:02X}60"


def run() -> None:
    """Launch the application."""
    App().run()
