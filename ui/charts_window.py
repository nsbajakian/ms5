"""A window that plots the game history: win rate, times, streaks and more.

The data work is in ``game.charts``; this module only draws its ``Chart``
values on a canvas. The window offers the mode (a level, or a drill or
rung), the range, and which chart to show, and redraws when any changes
or when the window is resized. With no games it shows a message instead.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Iterable
from typing import Final, Literal

from game import Chart, ChartKind, GameRecord, build_charts, mode_choices
from game.charts import RANGES, Series

from .darkmode import enable_dark_title_bar
from .scaling import dpi_factor
from .theme import (
    CHART_AXIS,
    CHART_COLORS,
    CHART_GRID,
    CHART_STREAK_COLORS,
    Theme,
)

Anchor = Literal["nw", "n", "ne", "w", "center", "e", "sw", "s", "se"]
TAG: Final = "chart"
WIDTH: Final = 680
HEIGHT: Final = 380
LEFT: Final = 56
RIGHT: Final = 20
TOP: Final = 56
BOTTOM: Final = 34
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
        self._theme = theme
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
        self.canvas = tk.Canvas(
            self.window,
            width=round(WIDTH * self._scale),
            height=round(HEIGHT * self._scale),
            bg=theme.background,
            highlightthickness=0,
        )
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
        for kind in ChartKind:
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
        self.canvas.delete(TAG)
        chart = self._charts.get(self.kind)
        width = max(self.canvas.winfo_width(), round(WIDTH * self._scale) // 2)
        height = max(self.canvas.winfo_height(), round(HEIGHT * self._scale) // 2)
        if chart is None or not chart.has_data:
            message = NO_GAMES if chart is None else chart.empty
            self._text(width / 2, height / 2, message, "center", size=12)
            return
        s = self._scale
        box = (LEFT * s, TOP * s, width - RIGHT * s, height - BOTTOM * s)
        self._text(box[0], 12 * s, f"{chart.title} ({chart.y_label})", "w", bold=True)
        self._axes(chart, box)
        colors = (
            CHART_STREAK_COLORS if chart.kind is ChartKind.STREAKS else CHART_COLORS
        )
        for index, series in enumerate(chart.series):
            self._line(chart, series, colors[index % len(colors)], box)
        self._legend(chart, colors, box)

    def _map(
        self, chart: Chart, box: tuple[float, float, float, float]
    ) -> Callable[[float, float], tuple[float, float]]:
        left, top, right, bottom = box
        (x0, x1), (y0, y1) = chart.x_range, chart.y_range

        def to_pixels(x: float, y: float) -> tuple[float, float]:
            return (
                left + (x - x0) / (x1 - x0) * (right - left),
                bottom - (y - y0) / (y1 - y0) * (bottom - top),
            )

        return to_pixels

    def _axes(self, chart: Chart, box: tuple[float, float, float, float]) -> None:
        left, top, right, bottom = box
        to_pixels = self._map(chart, box)
        for y in chart.y_ticks:
            py = to_pixels(chart.x_range[0], y)[1]
            self.canvas.create_line(left, py, right, py, fill=CHART_GRID, tags=TAG)
            self._text(left - 6 * self._scale, py, f"{y:g}", "e")
        for x in chart.x_ticks:
            px = to_pixels(x, chart.y_range[0])[0]
            self.canvas.create_line(
                px, bottom, px, bottom + 4 * self._scale, fill=CHART_AXIS, tags=TAG
            )
            self._text(px, bottom + 14 * self._scale, f"{x:g}", "center")
        self.canvas.create_line(left, top, left, bottom, fill=CHART_AXIS, tags=TAG)
        self.canvas.create_line(left, bottom, right, bottom, fill=CHART_AXIS, tags=TAG)
        if chart.y_range[0] < 0:
            zero = to_pixels(chart.x_range[0], 0)[1]
            self.canvas.create_line(left, zero, right, zero, fill=CHART_AXIS, tags=TAG)

    def _line(
        self,
        chart: Chart,
        series: Series,
        color: str,
        box: tuple[float, float, float, float],
    ) -> None:
        to_pixels = self._map(chart, box)
        points = list(series.points)
        if series.step:
            points = [
                p
                for (x, y), (nx, _) in zip(
                    points, [*points[1:], points[-1]], strict=True
                )
                for p in ((x, y), (nx, y))
            ]
        pixels = [c for point in points for c in to_pixels(*point)]
        if len(points) > 1:
            self.canvas.create_line(
                *pixels, fill=color, width=2 * self._scale, tags=TAG
            )
        if not series.step:
            radius = 3 * self._scale
            for x, y in series.points:
                px, py = to_pixels(x, y)
                self.canvas.create_oval(
                    px - radius,
                    py - radius,
                    px + radius,
                    py + radius,
                    fill=color,
                    outline=color,
                    tags=TAG,
                )

    def _legend(
        self,
        chart: Chart,
        colors: tuple[str, ...],
        box: tuple[float, float, float, float],
    ) -> None:
        s = self._scale
        x = box[0]
        y = 34 * s
        for index, series in enumerate(chart.series):
            color = colors[index % len(colors)]
            self.canvas.create_line(
                x, y, x + 16 * s, y, fill=color, width=2 * s, tags=TAG
            )
            item = self._text(x + 22 * s, y, series.label, "w")
            x = self.canvas.bbox(item)[2] + 16 * s

    def _text(
        self,
        x: float,
        y: float,
        text: str,
        anchor: Anchor,
        *,
        size: int = 10,
        bold: bool = False,
    ) -> int:
        return self.canvas.create_text(
            x,
            y,
            text=text,
            anchor=anchor,
            fill=self._theme.text,
            font=("TkDefaultFont", size, "bold" if bold else "normal"),
            tags=TAG,
        )

    def close(self) -> None:
        """Close the window."""
        self.window.destroy()
