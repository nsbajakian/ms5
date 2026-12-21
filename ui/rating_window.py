"""A window that charts each rule's skill rating over your games.

The ratings are folded in ``game.rating`` and the chart is worked out
by ``game.charts.rating_chart``; this module only draws it, with a
choice of range, and redraws when the range changes or the window is
resized.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Iterable
from typing import Final

from game import Chart, GameRecord
from game.charts import RANGES, rating_chart

from . import widgets
from .chart_canvas import ChartCanvas
from .scaling import dpi_factor
from .theme import PAD, Theme

CHART_HEIGHT: Final = 400


class RatingWindow:
    """The rating chart, read from the history's records."""

    def __init__(
        self,
        root: tk.Misc,
        theme: Theme,
        records: Callable[[], Iterable[GameRecord]],
    ) -> None:
        """Open the window and draw the chart.

        Args:
            root: Window it belongs to.
            theme: Colors.
            records: Gives the history's records, oldest first; called
                on each refresh.
        """
        self._records = records
        self.window = widgets.window(
            root, theme, "Skill ratings", on_close=self.close, resizable=True
        )
        bar = widgets.section(self.window, theme, first=True)
        self.range = widgets.Choice(
            bar, RANGES, RANGES[0][1], lambda _limit: self.refresh()
        )
        self.range.widget.pack(side="left")
        widgets.button_row(self.window, theme, close=self.close)
        body = widgets.section(self.window, theme)
        body.pack_configure(fill="both", expand=True, pady=(PAD, 0))
        self.chart = ChartCanvas(body, theme, dpi_factor(root), CHART_HEIGHT)
        self.canvas = self.chart.canvas
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _event: self.draw())
        self._chart: Chart = rating_chart([])
        self.refresh()

    def refresh(self) -> None:
        """Work the chart out again from the history, then draw."""
        self._chart = rating_chart(self._records(), self.range.get())
        self.draw()

    def draw(self) -> None:
        """Draw the chart worked out last."""
        self.chart.draw(self._chart, "")

    def close(self) -> None:
        """Close the window."""
        self.window.destroy()
