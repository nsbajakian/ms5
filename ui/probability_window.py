"""Probability training: estimate an undecided cell's mine chance.

The window draws the runner's position with the asked cell outlined, a
slider for the estimate in percent, and the runner's text. Once graded,
every hidden cell shows its exact chance, as the probability overlay
does. Dealing, grading and logging happen in ``game.estimation``. The
level menu starts a new runner; Calibration opens the chart of every
logged estimate against the truth.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Iterable
from typing import Final

from game.estimation import (
    START_ESTIMATE,
    EstimateRunner,
    calibration_chart,
    calibration_summary,
    logged_estimates,
)
from game.practice_log import Attempt
from game.puzzles import Stage
from generator import Level

from . import widgets
from .board_view import BoardView
from .chart_canvas import ChartCanvas
from .puzzle_window import POLL_MS, PuzzleBoard
from .scaling import dpi_factor
from .theme import GAP, PAD, PICK_COLOR, SECTION, Theme

MARK_TAG: Final = "estimate"
CHART_HEIGHT: Final = 420
ESTIMATE_LABEL: Final = "Your estimate of the mine chance:"


class ProbabilityWindow:
    """Show one runner's puzzles and take the player's estimates."""

    def __init__(
        self,
        root: tk.Tk,
        theme: Theme,
        make: Callable[[Level], EstimateRunner],
        attempts: Callable[[], Iterable[Attempt]],
        cell_size: int,
        level: Level,
    ) -> None:
        """Open the window and deal the first puzzle.

        Args:
            root: Main window.
            theme: Colors.
            make: Makes a runner for a level.
            attempts: Reads the practice log, for the calibration chart.
            cell_size: Cell edge in pixels.
            level: The first level.
        """
        self.root = root
        self.theme = theme
        self._make = make
        self._attempts = attempts
        self.runner = make(level)
        self.window = widgets.window(
            root, theme, "Probability training", on_close=self.close, transient=False
        )
        self._build_controls(level)
        widgets.button_row(
            self.window,
            theme,
            [("Calibration…", self.show_calibration)],
            close=self.close,
        )
        body = widgets.section(self.window, theme)
        self.board_view = BoardView(body, theme, cell_size)
        widgets.body_text(body, theme, ESTIMATE_LABEL, secondary=True)
        row = widgets.frame(body, theme)
        row.pack(fill="x", pady=(0, PAD))
        self.slider = widgets.Slider(row, 100, self._slid)
        self.slider.widget.pack(side="left", fill="x", expand=True)
        self.shown_estimate = tk.StringVar(master=self.window)
        shown = widgets.label(row, theme, textvariable=self.shown_estimate)
        shown.configure(width=5, anchor="e")
        shown.pack(side="left", padx=(PAD, 0))
        self.show_estimate(START_ESTIMATE)
        self.text = tk.StringVar(master=self.window)
        widgets.body_text(body, theme, textvariable=self.text)
        self.window.bind("<Return>", lambda _event: self.done())
        self._shown: PuzzleBoard | None = None
        self.calibration: CalibrationWindow | None = None
        self.runner.next()
        self.draw()
        self._after = self.window.after(POLL_MS, self._poll)

    def _build_controls(self, level: Level) -> None:
        bar = widgets.frame(
            widgets.section(self.window, self.theme, first=True), self.theme
        )
        bar.pack(fill="x")
        self.next_button = widgets.button(bar, "Next", self.next)
        self.next_button.pack(side="left")
        self.done_button = widgets.button(bar, "Done", self.done)
        self.done_button.pack(side="left", padx=(GAP, 0))
        self.level = widgets.Choice(bar, widgets.LEVELS, level, self._relevel)
        self.level.widget.pack(side="left", padx=(SECTION, 0))

    def _relevel(self, level: Level) -> None:
        self.runner.close()
        self.runner = self._make(level)
        self.runner.next()
        self.draw()

    def show_estimate(self, value: int) -> None:
        """Move the slider and its readout without changing the estimate.

        Args:
            value: The estimate in percent.
        """
        self.slider.set(value)
        self.shown_estimate.set(f"{value} %")

    def _slid(self, value: int) -> None:
        self.shown_estimate.set(f"{value} %")
        self.runner.set_estimate(value)

    def next(self) -> None:
        """Deal the next puzzle."""
        if self.runner.next():
            self.draw()

    def done(self) -> None:
        """Grade the estimate the slider shows."""
        self.runner.set_estimate(self.slider.get())
        if self.runner.finish() is not None:
            self.draw()
            if self.calibration is not None and self.calibration.is_open():
                self.calibration.refresh()

    def show_calibration(self) -> CalibrationWindow:
        """Open the calibration chart, or bring the open one up to date.

        Returns:
            The window.
        """
        if self.calibration is None or not self.calibration.is_open():
            self.calibration = CalibrationWindow(self.root, self.theme, self._attempts)
        else:
            self.calibration.refresh()
        return self.calibration

    def _poll(self) -> None:
        if self.runner.poll():
            self.show_estimate(self.runner.estimate)
            self.draw()
        self._after = self.window.after(POLL_MS, self._poll)

    def draw(self) -> None:
        """Bring the board, outline, slider, buttons and text up to date."""
        runner = self.runner
        self.text.set(runner.text())
        showing = runner.stage is Stage.SHOWING
        self.done_button.state(["!disabled"] if showing else ["disabled"])
        self.slider.enable(showing)
        canvas = self.board_view.canvas
        canvas.delete(MARK_TAG)
        puzzle = runner.puzzle
        if puzzle is None:
            return
        position = puzzle.position
        shown = PuzzleBoard(position.grid, position.board, position.revealed)
        if self._shown is None or self._shown.grid != shown.grid:
            self.board_view.resize(position.grid)
        self._shown = shown
        graded = runner.stage is Stage.GRADED
        self.board_view.draw(shown, puzzle.odds if graded else None, None)
        size = self.board_view.cell_size
        x, y = position.grid.coords(puzzle.cell)
        canvas.create_rectangle(
            x * size + 2,
            y * size + 2,
            (x + 1) * size - 2,
            (y + 1) * size - 2,
            outline=PICK_COLOR,
            width=3,
            tags=MARK_TAG,
        )

    def close(self) -> None:
        """Stop dealing and close the window (and its calibration chart)."""
        self.window.after_cancel(self._after)
        self.runner.close()
        if self.calibration is not None and self.calibration.is_open():
            self.calibration.close()
        self.window.destroy()


class CalibrationWindow:
    """The calibration chart and a summary of every logged estimate."""

    def __init__(
        self,
        root: tk.Misc,
        theme: Theme,
        attempts: Callable[[], Iterable[Attempt]],
    ) -> None:
        """Open the window and draw the chart.

        Args:
            root: Window it belongs to.
            theme: Colors.
            attempts: Reads the practice log; called on each refresh.
        """
        self._attempts = attempts
        self.window = widgets.window(
            root,
            theme,
            "Calibration",
            on_close=self.close,
            resizable=True,
            transient=False,
        )
        widgets.button_row(self.window, theme, close=self.close)
        top = widgets.section(self.window, theme, first=True)
        self.summary = tk.StringVar(master=self.window)
        widgets.body_text(top, theme, textvariable=self.summary)
        body = widgets.section(self.window, theme)
        body.pack_configure(fill="both", expand=True, pady=(PAD, 0))
        self.chart = ChartCanvas(body, theme, dpi_factor(root), CHART_HEIGHT)
        self.canvas = self.chart.canvas
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _event: self.draw())
        self._chart = calibration_chart([])
        self.refresh()

    def refresh(self) -> None:
        """Read the log again and redraw."""
        estimates = logged_estimates(self._attempts())
        self.summary.set(calibration_summary(estimates))
        self._chart = calibration_chart(estimates)
        self.draw()

    def draw(self) -> None:
        """Draw the chart worked out last."""
        self.chart.draw(self._chart, self._chart.empty)

    def is_open(self) -> bool:
        """Report whether the window still exists.

        Returns:
            True until it is closed.
        """
        return bool(self.window.winfo_exists())

    def close(self) -> None:
        """Close the window."""
        self.window.destroy()
