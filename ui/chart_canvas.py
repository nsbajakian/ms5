"""A canvas that draws one ``game.Chart``: axes, lines, points and a legend.

The charts window and the calibration chart of probability training both
draw on one. With no chart, or a chart without data, it shows a message.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from typing import Final, Literal

from game import Chart, ChartKind
from game.charts import Series

from .theme import (
    CHART_AXIS,
    CHART_COLORS,
    CHART_GRID,
    CHART_STREAK_COLORS,
    FONT_BODY,
    FONT_HEADING,
    FONT_SMALL,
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


class ChartCanvas:
    """Draw a chart on a canvas, scaled for the screen."""

    def __init__(
        self, parent: tk.Misc, theme: Theme, scale: float, height: int = HEIGHT
    ) -> None:
        """Make the canvas; the caller packs it.

        Args:
            parent: Widget to put the canvas in.
            theme: Colors.
            scale: Screen scale factor.
            height: Height before scaling.
        """
        self._theme = theme
        self._scale = scale
        self._height = height
        self.canvas = tk.Canvas(
            parent,
            width=round(WIDTH * scale),
            height=round(height * scale),
            bg=theme.background,
            highlightthickness=0,
        )

    def draw(self, chart: Chart | None, message: str) -> None:
        """Draw a chart, or a message when there is nothing to draw.

        Args:
            chart: The chart; None shows ``message``.
            message: Shown when there is no chart; a chart without data
                shows its own ``empty`` text.
        """
        self.canvas.delete(TAG)
        width = max(self.canvas.winfo_width(), round(WIDTH * self._scale) // 2)
        height = max(self.canvas.winfo_height(), round(self._height * self._scale) // 2)
        if chart is None or not chart.has_data:
            text = message if chart is None else chart.empty
            self._text(width / 2, height / 2, text, "center", font=FONT_BODY)
            return
        s = self._scale
        box = (LEFT * s, TOP * s, width - RIGHT * s, height - BOTTOM * s)
        self._text(
            box[0],
            12 * s,
            f"{chart.title} ({chart.y_label})",
            "w",
            font=FONT_HEADING,
            strong=True,
        )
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
            self._text(left - 6 * self._scale, py, f"{y:g}", "e", secondary=True)
        for x in chart.x_ticks:
            px = to_pixels(x, chart.y_range[0])[0]
            self.canvas.create_line(
                px, bottom, px, bottom + 4 * self._scale, fill=CHART_AXIS, tags=TAG
            )
            self._text(
                px, bottom + 14 * self._scale, f"{x:g}", "center", secondary=True
            )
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
        if series.dots and not series.step:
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
        font: str = FONT_SMALL,
        secondary: bool = False,
        strong: bool = False,
    ) -> int:
        theme = self._theme
        color = theme.secondary if secondary else theme.text
        if strong:
            color = theme.strong
        return self.canvas.create_text(
            x, y, text=text, anchor=anchor, fill=color, font=font, tags=TAG
        )
