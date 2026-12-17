"""A window for puzzles: find the move, the flash quiz and lessons.

The window draws the runner's position, passes clicks on to it and shows
its text; dealing, timing and grading all happen in ``game.puzzles``.
Picked cells get a dot. Once a puzzle is graded the mines are shown,
found cells are outlined green, missed ones yellow and wrong ones red,
and the deduction that explains the answer is outlined as a hint is.
The quiz window has a level menu; choosing a level starts a new runner.
A review window deals both kinds, so it has the Done button but no menu;
so does a lesson's window.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Final

from board import Board, Grid
from game.practice_log import PuzzleKind
from game.puzzles import PuzzleRunner, Stage
from game.whynot import why_not
from generator import Level

from .board_view import BoardView
from .darkmode import enable_dark_title_bar
from .theme import HIGHLIGHT_MINE, HIGHLIGHT_PREMISE, HIGHLIGHT_SAFE, Theme
from .whynot_window import WhyNotWindow

POLL_MS: Final = 100
MARK_TAG: Final = "puzzle"
TITLES: Final[dict[PuzzleKind | None, str]] = {
    None: "Review",
    PuzzleKind.FIND: "Find the move",
    PuzzleKind.QUIZ: "Flash quiz",
    PuzzleKind.LESSON: "Lesson puzzles",
}
PICK_COLOR: Final = "#6CA6FF"


@dataclass(frozen=True, slots=True)
class PuzzleBoard:
    """What the board view draws for a puzzle: its open cells, no flags or marks."""

    grid: Grid
    board: Board | None
    revealed: Mapping[int, int]
    flags: frozenset[int] = frozenset()
    marks: frozenset[int] = frozenset()
    notes: frozenset[int] = frozenset()
    exploded: int | None = None
    finished: bool = False


class PuzzleWindow:
    """Show one runner's puzzles and pass clicks on to it."""

    def __init__(
        self,
        root: tk.Tk,
        theme: Theme,
        make: Callable[[Level | None], PuzzleRunner],
        cell_size: int,
        level: Level | None = None,
    ) -> None:
        """Open the window and deal the first puzzle.

        Args:
            root: Main window.
            theme: Colors.
            make: Makes a runner; given the level for a quiz, None for
                find the move or a review.
            cell_size: Cell edge in pixels.
            level: The quiz's first level; None for find the move and
                for a review.
        """
        self.theme = theme
        self._make = make
        self.runner = make(level)
        self.window = tk.Toplevel(root)
        self.window.title(TITLES[self.runner.kind])
        self.window.configure(bg=theme.background)
        enable_dark_title_bar(self.window)
        self.level = tk.StringVar(
            master=self.window, value="" if level is None else level.value
        )
        self._build_controls(self.runner.kind)
        self.board_view = BoardView(self.window, theme, cell_size)
        self.board_view.canvas.bind("<Button-1>", self._clicked)
        self.text = tk.StringVar(master=self.window)
        tk.Label(
            self.window,
            textvariable=self.text,
            justify="left",
            anchor="w",
            wraplength=480,
            bg=theme.background,
            fg=theme.text,
        ).pack(fill="x", padx=8, pady=(0, 8))
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self._shown: PuzzleBoard | None = None
        self.runner.next()
        self.draw()
        self._after = self.window.after(POLL_MS, self._poll)

    def _build_controls(self, kind: PuzzleKind | None) -> None:
        theme = self.theme
        bar = tk.Frame(self.window, bg=theme.background)
        bar.pack(fill="x", padx=8, pady=8)
        self.next_button = tk.Button(bar, text="Next", command=self.next)
        self.next_button.pack(side="left")
        self.done_button = tk.Button(bar, text="Done", command=self.done)
        # "Why not?" is offered once a puzzle is graded, so it is no hint.
        self.why_button = tk.Button(bar, text="Why not?", command=self.ask_why_not)
        self.why_button.pack(side="right", padx=(6, 0))
        self.asking = False
        if kind is not PuzzleKind.FIND:
            self.done_button.pack(side="left", padx=(6, 0))
        if kind is PuzzleKind.QUIZ:
            values = [level.value for level in Level]
            menu = tk.OptionMenu(bar, self.level, *values, command=self._relevel)
            menu.pack(side="left", padx=(12, 0))
        self.timer = tk.StringVar(master=self.window)
        tk.Label(bar, textvariable=self.timer, bg=theme.background, fg=theme.text).pack(
            side="right"
        )

    def _relevel(self, value: object) -> None:
        self.runner.close()
        self.runner = self._make(Level(str(value)))
        self.runner.next()
        self.draw()

    def next(self) -> None:
        """Deal the next puzzle."""
        if self.runner.next():
            self.draw()

    def done(self) -> None:
        """Grade the quiz now."""
        if self.runner.finish() is not None:
            self.draw()

    def pick(self, cell: int) -> None:
        """Pick or take back a cell.

        Args:
            cell: The cell.
        """
        if self.runner.pick(cell):
            self.draw()

    def _clicked(self, event: tk.Event[tk.Canvas]) -> None:
        puzzle = self.runner.puzzle
        if puzzle is None:
            return
        cell = self.board_view.cell_at(event.x, event.y, puzzle.position.grid)
        if cell is not None and self.asking:
            self.why_not(cell)
        elif cell is not None:
            self.pick(cell)

    def ask_why_not(self) -> None:
        """Answer "why not?" for the next cell clicked, once graded."""
        if self.runner.stage is Stage.GRADED:
            self.asking = True
            self.text.set("Click a hidden cell to see why it can or cannot be decided.")

    def why_not(self, cell: int) -> WhyNotWindow | None:
        """Explain a cell of the graded puzzle's position.

        Args:
            cell: The cell asked about.

        Returns:
            The answer's window, or None when no puzzle is graded.
        """
        self.asking = False
        puzzle = self.runner.puzzle
        if puzzle is None or self.runner.stage is not Stage.GRADED:
            return None
        state = puzzle.position.state()
        size = self.board_view.cell_size
        self.text.set(self.runner.text())
        return WhyNotWindow(self.window, self.theme, why_not(state, cell), state, size)

    def _poll(self) -> None:
        if self.runner.poll():
            self.draw()
        else:
            self._draw_timer()
        self._after = self.window.after(POLL_MS, self._poll)

    def _draw_timer(self) -> None:
        left = self.runner.remaining()
        self.timer.set("" if left is None else f"{left:.0f} s left")

    def draw(self) -> None:
        """Bring the board, marks, buttons and text up to date."""
        runner = self.runner
        self.text.set(runner.text())
        self._draw_timer()
        self.why_button.configure(
            state="normal" if runner.stage is Stage.GRADED else "disabled"
        )
        puzzle = runner.puzzle
        # Find the move is graded at the first pick, so it is never "done".
        done = puzzle is not None and puzzle.kind is not PuzzleKind.FIND
        self.done_button.configure(
            state="normal" if runner.stage is Stage.SHOWING and done else "disabled"
        )
        canvas = self.board_view.canvas
        canvas.delete(MARK_TAG)
        if puzzle is None:
            return
        position = puzzle.position
        graded = runner.stage is Stage.GRADED
        shown = PuzzleBoard(
            position.grid, position.board, position.revealed, finished=graded
        )
        if self._shown is None or self._shown.grid != shown.grid:
            self.board_view.resize(position.grid)
        self._shown = shown
        self.board_view.draw(shown, None, runner.explanation())
        for cell in runner.picked:
            self._dot(cell, position.grid)
        result = runner.result
        if result is not None:
            for cells, color in (
                (result.found, HIGHLIGHT_SAFE[0]),
                (result.missed, HIGHLIGHT_PREMISE[0]),
                (result.wrong, HIGHLIGHT_MINE[0]),
            ):
                for cell in cells:
                    self._outline(cell, position.grid, color)

    def _dot(self, cell: int, grid: Grid) -> None:
        size = self.board_view.cell_size
        x, y = grid.coords(cell)
        r = max(3, size // 6)
        cx, cy = x * size + size // 2, y * size + size // 2
        self.board_view.canvas.create_oval(
            cx - r, cy - r, cx + r, cy + r, fill=PICK_COLOR, outline="", tags=MARK_TAG
        )

    def _outline(self, cell: int, grid: Grid, color: str) -> None:
        size = self.board_view.cell_size
        x, y = grid.coords(cell)
        self.board_view.canvas.create_rectangle(
            x * size + 2,
            y * size + 2,
            (x + 1) * size - 2,
            (y + 1) * size - 2,
            outline=color,
            width=3,
            tags=MARK_TAG,
        )

    def close(self) -> None:
        """Stop dealing and close the window."""
        self.window.after_cancel(self._after)
        self.runner.close()
        self.window.destroy()
