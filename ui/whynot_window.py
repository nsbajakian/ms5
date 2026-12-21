"""A window showing why a cell cannot be decided: two layouts that fit.

Each layout is drawn as a small board: the open numbers as the player
sees them, and the layout's mines on the hidden cells. The cell asked
about is outlined. The answer's text comes from ``game.whynot``.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from analysis import cell_name
from board import Board, Grid
from game.whynot import WhyNot
from solver import KnowledgeState

from . import widgets
from .board_view import BoardView
from .theme import GAP, HIGHLIGHT_PREMISE, PAD, Theme

SCALE: Final = 0.7
MIN_CELL: Final = 12
MARK_TAG: Final = "asked"
# Width in pixels at which the answer wraps.
WRAP: Final = 520


@dataclass(frozen=True, slots=True)
class LayoutBoard:
    """What the board view draws: the open cells and one layout's mines."""

    grid: Grid
    board: Board | None
    revealed: Mapping[int, int]
    flags: frozenset[int] = frozenset()
    marks: frozenset[int] = frozenset()
    notes: frozenset[int] = frozenset()
    exploded: int | None = None
    finished: bool = True


class WhyNotWindow:
    """Show a "why not?" answer, with its two layouts when there are any."""

    def __init__(
        self,
        root: tk.Misc,
        theme: Theme,
        answer: WhyNot,
        state: KnowledgeState,
        cell_size: int,
    ) -> None:
        """Open the window.

        Args:
            root: Parent window.
            theme: Colors.
            answer: The answer to show.
            state: The view it was worked out for.
            cell_size: The main board's cell edge; the layouts are drawn
                smaller.
        """
        self.window = widgets.window(
            root,
            theme,
            f"Why not {cell_name(state.grid, answer.cell)}?",
            on_close=self.close,
        )
        widgets.body_text(
            widgets.section(self.window, theme, first=True),
            theme,
            answer.text(state),
            wrap=WRAP,
        )
        widgets.button_row(self.window, theme, close=self.close)
        row = widgets.section(self.window, theme)
        row.pack_configure(fill="none", pady=(PAD, 0))
        size = max(MIN_CELL, round(cell_size * SCALE))
        self.views: list[BoardView] = []
        for caption, layout in (
            ("With a mine there", answer.with_mine),
            ("Without a mine there", answer.without_mine),
        ):
            if layout is None:
                continue
            frame = widgets.frame(row, theme)
            frame.pack(side="left", padx=GAP, anchor="n")
            widgets.label(frame, theme, caption, secondary=True).pack(
                anchor="w", pady=(0, GAP)
            )
            view = BoardView(frame, theme, size)
            view.resize(state.grid)
            shown = LayoutBoard(state.grid, Board(state.grid, layout), state.revealed)
            view.draw(shown, None, None)
            # Mines are drawn as shapes, not a font glyph, so the layouts
            # read the same whatever fonts are installed.
            for mine in sorted(layout - state.mines):
                mx, my = state.grid.coords(mine)
                pad = max(2, size // 4)
                view.canvas.create_rectangle(
                    mx * size + 1,
                    my * size + 1,
                    (mx + 1) * size - 1,
                    (my + 1) * size - 1,
                    fill=theme.mine,
                    outline="",
                    tags=MARK_TAG,
                )
                view.canvas.create_oval(
                    mx * size + pad,
                    my * size + pad,
                    (mx + 1) * size - pad,
                    (my + 1) * size - pad,
                    fill=theme.background,
                    outline="",
                    tags=MARK_TAG,
                )
            x, y = state.grid.coords(answer.cell)
            view.canvas.create_rectangle(
                x * size + 1,
                y * size + 1,
                (x + 1) * size - 1,
                (y + 1) * size - 1,
                outline=HIGHLIGHT_PREMISE[0],
                width=3,
                tags=MARK_TAG,
            )
            self.views.append(view)

    def close(self) -> None:
        """Close the window."""
        self.window.destroy()
