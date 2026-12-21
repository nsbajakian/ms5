"""A window that plots the game history: win rate, times, streaks and more.

The data work is in ``game.charts``; this module only draws its ``Chart``
values on a ``ChartCanvas``. The window offers the mode (a level, or a drill or
rung), the range, and which chart to show, and redraws when any changes
or when the window is resized. With no games it shows a message instead.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Iterable
from typing import Final

from game import Chart, ChartKind, GameRecord, build_charts, mode_choices
from game.charts import HISTORY_CHARTS, RANGES

from . import widgets
from .chart_canvas import TAG, ChartCanvas
from .scaling import dpi_factor
from .theme import GAP, PAD, Theme

__all__ = ["NO_GAMES", "TAG", "ChartsWindow"]

NO_GAMES: Final = "No games yet. Play a game and it shows up here."


class ChartsWindow:
    """Plot one chart at a time, from the history's records."""

    def __init__(
        self,
        root: tk.Tk,
        theme: Theme,
        records: Callable[[], Iterable[GameRecord]],
    ) -> None:
        """Open the window.

        Args:
            root: Main window.
            theme: Colors.
            records: Gives the history's records, oldest first; called
                each time the charts are worked out.
        """
        self._records = records
        self._scale = dpi_factor(root)
        self._charts: dict[ChartKind, Chart] = {}
        self.window = widgets.window(
            root, theme, "Charts", on_close=self.close, resizable=True, transient=False
        )
        history = list(records())
        self.choices = mode_choices(history)
        self.kind_var = tk.StringVar(master=self.window, value=ChartKind.WIN_RATE.value)
        bar = widgets.section(self.window, theme, first=True)
        self.mode: widgets.Choice[str] | None = None
        if self.choices:
            # Start with the mode of the newest game.
            keys = [c.key for c in self.choices]
            newest = history[-1].mode.key
            self.mode = widgets.Choice(
                bar,
                [(c.label, c.key) for c in self.choices],
                newest if newest in keys else keys[0],
                lambda _key: self.refresh(),
            )
            self.mode.widget.pack(side="left", padx=(0, GAP))
        self.range = widgets.Choice(
            bar, RANGES, RANGES[0][1], lambda _limit: self.refresh()
        )
        self.range.widget.pack(side="left")
        for kind in HISTORY_CHARTS:
            widgets.radio(
                bar, kind.value.capitalize(), kind.value, self.kind_var, self.draw
            ).pack(side="left", padx=(PAD, 0))
        widgets.button_row(self.window, theme, close=self.close)
        body = widgets.section(self.window, theme)
        body.pack_configure(fill="both", expand=True, pady=(PAD, 0))
        self.chart = ChartCanvas(body, theme, self._scale)
        self.canvas = self.chart.canvas
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _event: self.draw())
        self.refresh()

    @property
    def kind(self) -> ChartKind:
        """Return the chart being shown.

        Returns:
            The selected kind.
        """
        return ChartKind(self.kind_var.get())

    def refresh(self) -> None:
        """Work the charts out again from the history, then draw."""
        records = list(self._records())
        key = None if self.mode is None else self.mode.get()
        limit = self.range.get()
        self._charts = (
            {}
            if key is None
            else {c.kind: c for c in build_charts(records, key, limit)}
        )
        self.draw()

    def draw(self) -> None:
        """Draw the selected chart, or the message when there is no data."""
        self.chart.draw(self._charts.get(self.kind), NO_GAMES)

    def close(self) -> None:
        """Close the window."""
        self.window.destroy()
