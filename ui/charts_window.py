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

from .chart_canvas import TAG, ChartCanvas
from .darkmode import enable_dark_title_bar
from .scaling import dpi_factor
from .theme import Theme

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
        self.window = tk.Toplevel(root)
        self.window.title("Charts")
        self.window.configure(bg=theme.background)
        enable_dark_title_bar(self.window)
        history = list(records())
        self.choices = mode_choices(history)
        self.range_labels = [label for label, _ in RANGES]
        # Start with the mode of the newest game.
        newest = history[-1].mode.key if history else None
        last = next((c.label for c in self.choices if c.key == newest), "")
        self.mode_var = tk.StringVar(value=last)
        self.range_var = tk.StringVar(value=self.range_labels[0])
        self.kind_var = tk.StringVar(value=ChartKind.WIN_RATE.value)
        self._controls(theme)
        self.chart = ChartCanvas(self.window, theme, self._scale)
        self.canvas = self.chart.canvas
        self.canvas.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.canvas.bind("<Configure>", lambda _event: self.draw())
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    def _controls(self, theme: Theme) -> None:
        bar = tk.Frame(self.window, bg=theme.background)
        bar.pack(fill="x", padx=8, pady=8)
        if self.choices:
            tk.OptionMenu(
                bar,
                self.mode_var,
                *(c.label for c in self.choices),
                command=lambda _value: self.refresh(),
            ).pack(side="left")
        tk.OptionMenu(
            bar,
            self.range_var,
            *self.range_labels,
            command=lambda _value: self.refresh(),
        ).pack(side="left", padx=(4, 12))
        for kind in HISTORY_CHARTS:
            tk.Radiobutton(
                bar,
                text=kind.value.capitalize(),
                value=kind.value,
                variable=self.kind_var,
                command=self.draw,
                bg=theme.background,
                fg=theme.text,
                selectcolor=theme.hidden,
                activebackground=theme.background,
                activeforeground=theme.text,
            ).pack(side="left")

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
        keys = {c.label: c.key for c in self.choices}
        key = keys.get(self.mode_var.get())
        limit = dict(RANGES)[self.range_var.get()]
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
