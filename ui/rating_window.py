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

from .chart_canvas import ChartCanvas
from .darkmode import enable_dark_title_bar
from .scaling import dpi_factor
from .theme import Theme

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
        self.window = tk.Toplevel(root)
        self.window.title("Skill ratings")
        self.window.configure(bg=theme.background)
        enable_dark_title_bar(self.window)
        self.range_labels = [label for label, _ in RANGES]
        self.range_var = tk.StringVar(master=self.window, value=self.range_labels[0])
        bar = tk.Frame(self.window, bg=theme.background)
        bar.pack(fill="x", padx=8, pady=8)
        tk.OptionMenu(
            bar,
            self.range_var,
            *self.range_labels,
            command=lambda _value: self.refresh(),
        ).pack(side="left")
        self.chart = ChartCanvas(self.window, theme, dpi_factor(root), CHART_HEIGHT)
        self.canvas = self.chart.canvas
        self.canvas.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.canvas.bind("<Configure>", lambda _event: self.draw())
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self._chart: Chart = rating_chart([])
        self.refresh()

    def refresh(self) -> None:
        """Work the chart out again from the history, then draw."""
        limit = dict(RANGES)[self.range_var.get()]
        self._chart = rating_chart(self._records(), limit)
        self.draw()

    def draw(self) -> None:
        """Draw the chart worked out last."""
        self.chart.draw(self._chart, "")

    def close(self) -> None:
        """Close the window."""
        self.window.destroy()
