"""The board canvas: cell geometry, cell drawing and hint highlights."""

from __future__ import annotations

import tkinter as tk

from analysis import Explanation
from board import Grid
from game import Game
from solver import ProbabilityResult, ProbabilityStatus

from .scaling import BASE_CELL, number_font, small_font, symbol_font
from .theme import (
    HIGHLIGHT_MINE,
    HIGHLIGHT_PREMISE,
    HIGHLIGHT_SAFE,
    HIGHLIGHT_SOURCE,
    NUMBER_COLORS,
    Theme,
    risk_color,
)

CELL = BASE_CELL
CURSOR_COLOR = "#FFFFFF"


class BoardView:
    """Draw a game on a canvas and map pointer positions to cells."""

    def __init__(self, parent: tk.Misc, theme: Theme, cell_size: int = CELL) -> None:
        """Create and pack the canvas.

        Args:
            parent: Containing widget.
            theme: Colours.
            cell_size: Cell edge in pixels.
        """
        self.theme = theme
        self.cell_size = cell_size
        # Keyboard cursor cell, or None while hidden.
        self.cursor: int | None = None
        self.canvas = tk.Canvas(parent, bg=theme.background, highlightthickness=0)
        self.canvas.pack(padx=8, pady=(0, 4))

    def set_cell_size(self, size: int, grid: Grid) -> None:
        """Change the cell edge and resize the canvas to match.

        Args:
            size: Cell edge in pixels.
            grid: Board geometry.
        """
        self.cell_size = size
        self.resize(grid)

    def resize(self, grid: Grid) -> None:
        """Size the canvas to a grid.

        Args:
            grid: Board geometry.
        """
        size = self.cell_size
        self.canvas.configure(width=grid.width * size, height=grid.height * size)

    def cell_at(self, x: int, y: int, grid: Grid) -> int | None:
        """Map a canvas position to a cell.

        Args:
            x: Canvas x in pixels.
            y: Canvas y in pixels.
            grid: Board geometry.

        Returns:
            Cell id, or None outside the grid.
        """
        column, row = x // self.cell_size, y // self.cell_size
        return grid.cell(column, row) if grid.contains(column, row) else None

    def draw(
        self,
        game: Game,
        odds: ProbabilityResult | None,
        highlight: Explanation | None,
    ) -> None:
        """Redraw every cell, then the highlight.

        Args:
            game: Game to draw.
            odds: Probabilities to overlay on hidden cells, if any.
            highlight: Deduction to outline, if any.
        """
        theme, canvas, size = self.theme, self.canvas, self.cell_size
        canvas.delete("all")
        board = game.board
        show_mines = game.finished and board is not None
        exact = odds is not None and odds.status is ProbabilityStatus.EXACT
        for cell in game.grid.cells():
            x, y = game.grid.coords(cell)
            x1, y1 = x * size, y * size
            opened = cell in game.revealed
            fill = theme.opened if opened else theme.hidden
            if cell == game.exploded:
                fill = theme.mine
            canvas.create_rectangle(
                x1, y1, x1 + size, y1 + size, fill=fill, outline=theme.outline
            )
            center = (x1 + size // 2, y1 + size // 2)
            if cell in game.flags:
                canvas.create_text(
                    *center, text="⚑", fill=theme.flag, font=symbol_font(size)
                )
            elif show_mines and board is not None and board.is_mine(cell):
                canvas.create_text(
                    *center, text="●", fill=theme.text, font=symbol_font(size)
                )
            elif opened and game.revealed[cell]:
                clue = game.revealed[cell]
                canvas.create_text(
                    *center,
                    text=str(clue),
                    fill=NUMBER_COLORS[clue],
                    font=number_font(size),
                )
            elif exact and odds is not None and cell in odds.mine_probability:
                p = odds.probability(cell)
                canvas.create_text(
                    *center,
                    text=f"{round(p * 100)}",
                    fill=risk_color(p),
                    font=small_font(size),
                )
        if highlight is not None:
            self.draw_highlight(highlight, game.grid)
        self.draw_cursor(game.grid)

    def draw_cursor(self, grid: Grid) -> None:
        """Outline the keyboard cursor's cell, replacing any earlier outline.

        Args:
            grid: Board geometry.
        """
        self.canvas.delete("cursor")
        if self.cursor is None:
            return
        size = self.cell_size
        x, y = grid.coords(self.cursor)
        self.canvas.create_rectangle(
            x * size + 1,
            y * size + 1,
            (x + 1) * size - 1,
            (y + 1) * size - 1,
            outline=CURSOR_COLOR,
            width=2,
            dash=(3, 2),
            tags=("cursor",),
        )

    def draw_highlight(self, item: Explanation, grid: Grid) -> None:
        """Outline a deduction's premises, sources and conclusions.

        Args:
            item: Explanation to outline.
            grid: Board geometry.
        """
        size = self.cell_size
        layers = (
            (item.premise_cells, HIGHLIGHT_PREMISE),
            (item.sources, HIGHLIGHT_SOURCE),
            (item.safe, HIGHLIGHT_SAFE),
            (item.mines, HIGHLIGHT_MINE),
        )
        for cells, (color, width) in layers:
            for cell in cells:
                x, y = grid.coords(cell)
                self.canvas.create_rectangle(
                    x * size + 2,
                    y * size + 2,
                    (x + 1) * size - 2,
                    (y + 1) * size - 2,
                    outline=color,
                    width=width,
                )
