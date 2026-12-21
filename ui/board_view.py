"""The board canvas: cell geometry, cell drawing and hint highlights."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Mapping
from typing import Protocol

from analysis import Explanation
from board import Board, Grid
from game import FlagWarnings
from solver import ProbabilityResult, ProbabilityStatus

from .scaling import BASE_CELL, number_font, small_font, symbol_font
from .theme import (
    FONT_TITLE,
    GAP,
    HIGHLIGHT_MINE,
    HIGHLIGHT_PREMISE,
    HIGHLIGHT_SAFE,
    HIGHLIGHT_SOURCE,
    NUMBER_COLORS,
    PAD,
    WARN_FLAG,
    WARN_NUMBER,
    Theme,
    risk_color,
)

CELL = BASE_CELL
HIGHLIGHT_TAG = "highlight"
WARNING_TAG = "warning"
MARK_TAG = "mark"
START_TAG = "start"

# A cell's appearance: fill, text, text color, font.
_Font = tuple[str, int] | tuple[str, int, str]
_Look = tuple[str, str, str, _Font]
# Matches no real appearance, so a rebuilt cell is always configured.
_BLANK: _Look = ("", "", "", ("", 0))


class BoardState(Protocol):
    """What the canvas needs to draw a position: a game, or a replay."""

    @property
    def grid(self) -> Grid:
        """Return the board geometry."""

    @property
    def board(self) -> Board | None:
        """Return the board once it exists."""

    @property
    def revealed(self) -> Mapping[int, int]:
        """Return the clue of each opened cell."""

    @property
    def flags(self) -> frozenset[int]:
        """Return the flagged cells."""

    @property
    def marks(self) -> frozenset[int]:
        """Return the cells marked as safe."""

    @property
    def notes(self) -> frozenset[int]:
        """Return the cells that carry a note."""

    @property
    def exploded(self) -> int | None:
        """Return the mine that ended the game, if any."""

    @property
    def finished(self) -> bool:
        """Report whether the game is over, so mines are shown."""


def _number_color(value: int, theme: Theme) -> str:
    # Effective numbers: below zero is too many flags, zero is done.
    if value < 0:
        return theme.warning
    return NUMBER_COLORS[value] if value else theme.text


class BoardView:
    """Draw a game on a canvas and map pointer positions to cells."""

    def __init__(self, parent: tk.Misc, theme: Theme, cell_size: int = CELL) -> None:
        """Create and pack the canvas.

        Args:
            parent: Containing widget.
            theme: Colors.
            cell_size: Cell edge in pixels.
        """
        self.theme = theme
        self.cell_size = cell_size
        self.canvas = tk.Canvas(parent, bg=theme.background, highlightthickness=0)
        self.canvas.pack(padx=PAD, pady=(0, GAP))
        # Canvas items and the appearance last drawn, per cell.
        self._game: BoardState | None = None
        self._items: list[tuple[int, int]] = []
        self._shown: list[_Look] = []
        self.full_redraws = 0

    def set_cell_size(self, size: int, grid: Grid) -> None:
        """Change the cell edge and resize the canvas to match.

        Args:
            size: Cell edge in pixels.
            grid: Board geometry.
        """
        self.cell_size = size
        self.resize(grid)

    def resize(self, grid: Grid) -> None:
        """Size the canvas to a grid; the next draw rebuilds every cell.

        Args:
            grid: Board geometry.
        """
        size = self.cell_size
        self.canvas.configure(width=grid.width * size, height=grid.height * size)
        self._game = None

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

    def where_in(self, x: int, y: int, cell: int, grid: Grid) -> tuple[float, float]:
        """Say where in a cell a canvas position is.

        Args:
            x: Canvas x in pixels.
            y: Canvas y in pixels.
            cell: The cell.
            grid: Board geometry.

        Returns:
            Each coordinate from 0 (left or top edge) to 1 (right or
            bottom), clamped for a position outside the cell.
        """
        column, row = grid.coords(cell)
        size = self.cell_size

        def share(pixel: int, start: int) -> float:
            return min(1.0, max(0.0, (pixel - start * size) / size))

        return share(x, column), share(y, row)

    def draw(
        self,
        game: BoardState,
        odds: ProbabilityResult | None,
        highlight: Explanation | None,
        cursor: int | None = None,
        fills: Mapping[int, str] | None = None,
        numbers: Mapping[int, int] | None = None,
        warnings: FlagWarnings | None = None,
        start: int | None = None,
    ) -> None:
        """Bring the canvas up to date, then redraw the highlight and cursor.

        Each cell keeps one rectangle and one text item. Only cells whose
        appearance changed are reconfigured; everything is rebuilt only
        for a new game or a new grid.

        Args:
            game: Game to draw.
            odds: Probabilities to overlay on hidden cells, if any.
            highlight: Deduction to outline, if any.
            cursor: Keyboard cursor's cell, or None while hidden.
            fills: Fill colors that replace the opened color for some
                opened cells, such as a replay's heatmap.
            numbers: Numbers to show instead of the clues of some opened
                cells, such as the effective numbers.
            warnings: Flags and numbers to outline as wrong, if any.
            start: The cell a custom board must start from, outlined
                until the game starts.
        """
        if game is not self._game or len(self._items) != game.grid.size:
            self._rebuild(game)
        canvas = self.canvas
        for cell, look in enumerate(
            self._looks(game, odds, fills or {}, numbers or {})
        ):
            if look == self._shown[cell]:
                continue
            fill, text, color, font = look
            rect, label = self._items[cell]
            canvas.itemconfigure(rect, fill=fill)
            canvas.itemconfigure(label, text=text, fill=color, font=font)
            self._shown[cell] = look
        self.draw_marks(game)
        canvas.delete(HIGHLIGHT_TAG)
        if highlight is not None:
            self.draw_highlight(highlight, game.grid)
        canvas.delete(WARNING_TAG)
        if warnings is not None:
            self.draw_warnings(warnings, game.grid)
        self.draw_start(start, game.grid)
        self.draw_cursor(cursor, game.grid)

    def draw_start(self, cell: int | None, grid: Grid) -> None:
        """Outline the cell a custom board starts from, replacing any earlier one.

        Args:
            cell: The first click, or None to only erase the outline.
            grid: Board geometry.
        """
        self.canvas.delete(START_TAG)
        if cell is None:
            return
        size = self.cell_size
        x, y = grid.coords(cell)
        self.canvas.create_rectangle(
            x * size + 2,
            y * size + 2,
            (x + 1) * size - 2,
            (y + 1) * size - 2,
            outline=HIGHLIGHT_SAFE[0],
            width=3,
            tags=(START_TAG,),
        )

    def cover(self, grid: Grid, text: str) -> None:
        """Hide the board behind a plain cover, as while paused.

        The next ``draw`` rebuilds every cell.

        Args:
            grid: Board geometry.
            text: What to show on the cover.
        """
        canvas, size = self.canvas, self.cell_size
        canvas.delete("all")
        self._game = None
        self._items = []
        width, height = grid.width * size, grid.height * size
        canvas.create_rectangle(
            0, 0, width, height, fill=self.theme.hidden, outline=self.theme.outline
        )
        canvas.create_text(
            width // 2,
            height // 2,
            text=text,
            fill=self.theme.text,
            font=FONT_TITLE,
            justify="center",
            width=max(width - 16, 1),
        )

    def _rebuild(self, game: BoardState) -> None:
        # One rectangle and one (initially empty) text item per cell.
        canvas, size, theme = self.canvas, self.cell_size, self.theme
        canvas.delete("all")
        self.full_redraws += 1
        self._game = game
        self._items = []
        for cell in game.grid.cells():
            x, y = game.grid.coords(cell)
            x1, y1 = x * size, y * size
            rect = canvas.create_rectangle(
                x1, y1, x1 + size, y1 + size, fill=theme.hidden, outline=theme.outline
            )
            label = canvas.create_text(x1 + size // 2, y1 + size // 2, text="")
            self._items.append((rect, label))
        self._shown = [_BLANK] * game.grid.size

    def _looks(
        self,
        game: BoardState,
        odds: ProbabilityResult | None,
        fills: Mapping[int, str],
        numbers: Mapping[int, int],
    ) -> list[_Look]:
        theme, size = self.theme, self.cell_size
        clue_font, odds_font, symbol = (
            number_font(size),
            small_font(size),
            symbol_font(size),
        )
        board = game.board
        show_mines = game.finished and board is not None
        exact = odds is not None and odds.status is ProbabilityStatus.EXACT
        revealed, flags, exploded = game.revealed, game.flags, game.exploded
        marks = game.marks | game.notes
        looks: list[_Look] = []
        for cell in game.grid.cells():
            opened = cell in revealed
            fill = fills.get(cell, theme.opened) if opened else theme.hidden
            if cell == exploded:
                fill = theme.mine
            text, color = "", theme.text
            font: _Font = clue_font
            if cell in flags:
                text, color, font = "⚑", theme.flag, symbol
            elif show_mines and board is not None and board.is_mine(cell):
                text, font = "●", symbol
            elif cell in marks:
                pass  # drawn by ``draw_marks`` as an inset border
            elif cell in numbers:
                shown = numbers[cell]
                text, color = str(shown), _number_color(shown, theme)
            elif opened and revealed[cell]:
                clue = revealed[cell]
                text, color = str(clue), NUMBER_COLORS[clue]
            elif exact and odds is not None and cell in odds.mine_probability:
                p = odds.probability(cell)
                text, color, font = f"{round(p * 100)}", risk_color(p), odds_font
            looks.append((fill, text, color, font))
        return looks

    def draw_marks(self, game: BoardState) -> None:
        """Outline each mark and note with a border inset from the cell's edges.

        Safe marks are red-ish and notes blue-ish.

        Args:
            game: Game whose marks and notes to draw.
        """
        canvas, size = self.canvas, self.cell_size
        canvas.delete(MARK_TAG)
        inset = max(4, size // 5)
        for cells, color in (
            (game.marks, self.theme.mark),
            (game.notes, self.theme.note),
        ):
            for cell in cells:
                x, y = game.grid.coords(cell)
                canvas.create_rectangle(
                    x * size + inset,
                    y * size + inset,
                    (x + 1) * size - inset,
                    (y + 1) * size - inset,
                    outline=color,
                    width=2,
                    tags=(MARK_TAG,),
                )

    def draw_warnings(self, warnings: FlagWarnings, grid: Grid) -> None:
        """Outline the flags and numbers the flag check found wrong.

        Args:
            warnings: What the check found.
            grid: Board geometry.
        """
        size = self.cell_size
        layers = (
            (warnings.over_flagged, WARN_NUMBER),
            (warnings.wrong_flags, WARN_FLAG),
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
                    tags=(WARNING_TAG,),
                )

    def draw_cursor(self, cell: int | None, grid: Grid) -> None:
        """Outline the keyboard cursor's cell, replacing any earlier outline.

        Args:
            cell: Cursor's cell, or None to only erase the outline.
            grid: Board geometry.
        """
        self.canvas.delete("cursor")
        if cell is None:
            return
        size = self.cell_size
        x, y = grid.coords(cell)
        self.canvas.create_rectangle(
            x * size + 1,
            y * size + 1,
            (x + 1) * size - 1,
            (y + 1) * size - 1,
            outline=self.theme.cursor,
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
                    tags=HIGHLIGHT_TAG,
                )
