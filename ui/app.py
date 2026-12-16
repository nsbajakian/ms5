"""Tkinter front end. All rules live in ``game``; this module only draws
and forwards input."""

from __future__ import annotations

import os
import sys
import time
import tkinter as tk
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from tkinter import filedialog
from typing import Any

from analysis import Explanation, cell_name, explain
from game import Game, GameStatus, SaveError, dumps, loads
from generator import PRESETS, Generator, Level
from solver import ProbabilityEngine, ProbabilityResult, ProbabilityStatus

CELL = 28
SAVE_SUFFIX = ".ms4.json"
MOD = "Command" if sys.platform == "darwin" else "Control"
MOD_LABEL = "Cmd" if sys.platform == "darwin" else "Ctrl"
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
        # Shown only after a loss; starts a new game at the same level.
        self.restart_button = tk.Button(
            bar, text="Restart", command=lambda: self.new_game(self.level)
        )
        self.canvas = tk.Canvas(
            self.root, bg=self.theme.background, highlightthickness=0
        )
        self.canvas.pack(padx=8, pady=(0, 4))
        self.explanation = tk.Text(
            self.root,
            height=4,
            wrap="word",
            bg=self.theme.hidden,
            fg=self.theme.text,
            relief="flat",
            padx=6,
            pady=4,
        )
        self.explanation.pack(fill="x", padx=8, pady=(0, 8))
        self.explanation.configure(state="disabled")
        self.highlight: Explanation | None = None
        self.autoplay = False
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
        game_menu.add_command(
            label="Save…", accelerator=f"{MOD_LABEL}+S", command=self.save_dialog
        )
        game_menu.add_command(
            label="Open…", accelerator=f"{MOD_LABEL}+O", command=self.open_dialog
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

    def say(self, text: str) -> None:
        """Show text in the explanation panel.

        Args:
            text: Text to show.
        """
        self.explanation.configure(state="normal")
        self.explanation.delete("1.0", "end")
        self.explanation.insert("1.0", text)
        self.explanation.configure(state="disabled")

    def show_hint(self) -> None:
        """Highlight and explain the next deduction."""
        hint = self.game.hint()
        self.highlight = hint.explanation
        if hint.explanation is None:
            self.say("No hint available." if not self.game.finished else "")
        else:
            warning = ""
            if hint.wrong_flags:
                names = ", ".join(
                    cell_name(self.game.grid, c) for c in sorted(hint.wrong_flags)
                )
                warning = f"\nCareful: the flag on {names} is wrong."
            self.say(f"{hint.explanation.rule.value}: {hint.explanation.text}{warning}")
        self.draw(keep_highlight=True)

    def auto_step(self) -> None:
        """Play the next deduction."""
        if self.game.status is not GameStatus.PLAYING:
            self.autoplay = False
            return
        hint = self.game.auto_step(time.monotonic())
        self.highlight = hint.explanation
        if hint.explanation is not None:
            self.say(f"{hint.explanation.rule.value}: {hint.explanation.text}")
        else:
            self.autoplay = False
        self.draw(keep_highlight=True)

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
            self.root.after(250, self._autoplay_tick)

    def show_proof(self) -> None:
        """Open a window listing the published proof, step by step."""
        generated = self.game.generated
        if generated is None:
            self.say("Start a game first: the board is generated on the first click.")
            return
        grid = self.game.grid
        explanations = [explain(step, grid) for step in generated.proof.steps]
        window = tk.Toplevel(self.root)
        window.title("Proof")
        window.configure(bg=self.theme.background)
        listbox = tk.Listbox(
            window,
            width=60,
            height=24,
            bg=self.theme.hidden,
            fg=self.theme.text,
            selectbackground=self.theme.opened,
        )
        for index, item in enumerate(explanations, start=1):
            decided = len(item.safe) + len(item.mines)
            listbox.insert(
                "end",
                f"{index:>3}. T{generated.proof.steps[index - 1].tier} "
                f"{item.rule.value:<8} decides {decided} cell(s)",
            )
        listbox.pack(fill="both", expand=True, padx=8, pady=8)

        def on_select(_event: object) -> None:
            chosen = listbox.curselection()  # type: ignore[no-untyped-call]  # untyped in typeshed
            if chosen:
                item = explanations[chosen[0]]
                self.highlight = item
                self.say(f"{item.rule.value}: {item.text}")
                self.draw(keep_highlight=True)

        listbox.bind("<<ListboxSelect>>", on_select)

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

    def save_dialog(self) -> None:
        """Ask for a file name and save the game there."""
        if self.pending is not None:
            return
        if self.game.generated is None:
            self.save_to(None)
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save game",
            defaultextension=SAVE_SUFFIX,
            filetypes=[("Minesweeper save", f"*{SAVE_SUFFIX}")],
        )
        if path:
            self.save_to(Path(path))

    def save_to(self, path: Path | None) -> bool:
        """Save the game, reporting problems in the explanation panel.

        Args:
            path: Destination file; None only checks that saving is
                possible.

        Returns:
            True when the game was written.
        """
        try:
            text = dumps(self.game, time.monotonic())
        except SaveError as error:
            self.say(str(error))
            return False
        if path is None:
            return False
        try:
            path.write_text(text, encoding="utf-8")
        except OSError as error:
            self.say(f"Could not save: {error}")
            return False
        self.say(f"Saved to {path.name}.")
        return True

    def open_dialog(self) -> None:
        """Ask for a save file and load it."""
        if self.pending is not None:
            return
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Open game",
            filetypes=[("Minesweeper save", f"*{SAVE_SUFFIX}"), ("All files", "*")],
        )
        if path:
            self.load_from(Path(path))

    def load_from(self, path: Path) -> None:
        """Load a saved game in the background.

        Loading regenerates and verifies the board, which can take a few
        seconds; the current game stays until it succeeds.

        Args:
            path: Save file.
        """
        if self.pending is not None:
            return
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            self.say(f"Could not open: {error}")
            return
        self._submit(
            partial(loads, text, time.monotonic(), self.generator),
            "Loading…",
            self._loaded,
        )

    def _loaded(self, future: Future[Any]) -> None:
        try:
            game = future.result()
        except SaveError as error:
            self.say(str(error))
            return
        assert isinstance(game, Game) and game.generated is not None
        self._install(game)
        request = game.generated.request
        for level, preset in PRESETS.items():
            if (
                preset.width,
                preset.height,
                preset.mines,
                preset.difficulty,
            ) == (request.width, request.height, request.mines, request.difficulty):
                self.level = level
                break
        self.say("Game loaded.")

    def _install(self, game: Game) -> None:
        self.game = game
        self.autoplay = False
        grid = game.grid
        self.canvas.configure(width=grid.width * CELL, height=grid.height * CELL)
        self.draw()

    def _submit(
        self,
        work: Callable[[], Any],
        message: str,
        done: Callable[[Future[Any]], None],
    ) -> None:
        self.pending = self.executor.submit(work)
        self._pending_done = done
        self.status.set(message)
        self.root.after(30, self._poll)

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
        self._install(Game.for_level(level, seed=self.seed, generator=self.generator))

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

    def _poll(self) -> None:
        if self.pending is None:
            return
        if not self.pending.done():
            self.root.after(30, self._poll)
            return
        future, self.pending = self.pending, None
        self._pending_done(future)
        self.draw(keep_highlight=True)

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
            GameStatus.LOST: "Boom.",
        }[game.status]
        self.status.set(f"Mines {game.mines_left:>3}   Time {seconds:>4}   {text}")
        lost = game.status is GameStatus.LOST
        if lost and not self.restart_button.winfo_ismapped():
            self.restart_button.pack(side="right", padx=8, pady=4)
        elif not lost and self.restart_button.winfo_ismapped():
            self.restart_button.pack_forget()

    def draw(self, keep_highlight: bool = False) -> None:
        """Redraw the whole board.

        Args:
            keep_highlight: Keep the current hint highlight; any other
                redraw follows a move and clears it.
        """
        if not keep_highlight:
            self.highlight = None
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
        if self.highlight is not None:
            self._draw_highlight(self.highlight)
        self._update_status()
        if odds is not None and not exact:
            self.status.set(self.status.get() + "  (probabilities unavailable)")

    def _draw_highlight(self, item: Explanation) -> None:
        layers = (
            (item.premise_cells, "#E0C341", 1),
            (item.sources, "#6CA6FF", 2),
            (item.safe, "#6FCF7F", 3),
            (item.mines, "#FF5C5C", 3),
        )
        for cells, color, width in layers:
            for cell in cells:
                x, y = self.game.grid.coords(cell)
                self.canvas.create_rectangle(
                    x * CELL + 2,
                    y * CELL + 2,
                    (x + 1) * CELL - 2,
                    (y + 1) * CELL - 2,
                    outline=color,
                    width=width,
                )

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


def _risk_color(probability: float) -> str:
    """Blend from green (safe) to red (mine)."""
    red = int(80 + 175 * probability)
    green = int(80 + 175 * (1 - probability))
    return f"#{red:02X}{green:02X}60"


def run() -> None:
    """Launch the application."""
    App().run()
