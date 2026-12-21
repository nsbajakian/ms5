"""The weekly plan's window: the week's focus, its tasks and their progress.

The plan is built and its progress folded in ``game.weekly``; this
window only shows it, with a button per task that hands the task back
to the app to start. It reads the plan again when it gets the focus,
so progress made in other windows shows up.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from functools import partial
from tkinter import ttk

from game.weekly import Task, WeekPlan

from . import widgets
from .theme import GAP, PAD, SECTION, Theme


class WeekWindow:
    """Show this week's plan."""

    def __init__(
        self,
        root: tk.Misc,
        theme: Theme,
        plan: Callable[[], WeekPlan],
        start: Callable[[Task], object],
    ) -> None:
        """Open the window.

        Args:
            root: Main window.
            theme: Colors.
            plan: Builds the plan with its current progress.
            start: Starts a task (opens its window or game).
        """
        self.theme = theme
        self._plan = plan
        self._start = start
        self.window = widgets.window(root, theme, "This week", on_close=self.close)
        self.heading = tk.StringVar(master=self.window)
        self.focus = tk.StringVar(master=self.window)
        self.summary = tk.StringVar(master=self.window)
        top = widgets.section(self.window, theme, first=True)
        title = widgets.heading(top, theme, "")
        title.configure(textvariable=self.heading)
        title.pack(fill="x", pady=(0, PAD))
        widgets.body_text(top, theme, textvariable=self.focus)
        tasks = widgets.section(self.window, theme, "Tasks")
        self.table = widgets.frame(tasks, theme)
        self.table.pack(fill="x")
        widgets.body_text(
            widgets.section(self.window, theme),
            theme,
            textvariable=self.summary,
            secondary=True,
        )
        widgets.button_row(self.window, theme, close=self.close)
        self.rows: list[tuple[tk.Label, tk.Label, ttk.Button]] = []
        self.plan = plan()
        self.window.bind("<FocusIn>", self._focused)
        self.draw()

    def _focused(self, event: tk.Event[tk.Misc]) -> None:
        # The binding also fires for the window's widgets; once is enough.
        if event.widget is self.window:
            self.refresh()

    def refresh(self) -> None:
        """Build the plan again and redraw."""
        self.plan = self._plan()
        self.draw()

    def draw(self) -> None:
        """Show the plan read last."""
        plan = self.plan
        self.heading.set(plan.heading)
        self.focus.set("Focus this week:\n" + "\n".join(plan.focus_lines()))
        self.summary.set(plan.summary)
        # Rows are kept and updated in place, so a click that brings the
        # window into focus is not lost to a rebuilt button.
        if len(self.rows) != len(plan.tasks):
            for child in self.table.winfo_children():
                child.destroy()
            self.rows = [self._row(row) for row in range(len(plan.tasks))]
        for (text, progress, button), task in zip(self.rows, plan.tasks, strict=True):
            text.configure(text=task.text)
            progress.configure(text=task.progress)
            button.configure(text=task.action, command=partial(self._start, task))

    def _row(self, row: int) -> tuple[tk.Label, tk.Label, ttk.Button]:
        text = widgets.label(self.table, self.theme)
        text.grid(row=row, column=0, sticky="w", pady=(0, GAP))
        progress = widgets.label(self.table, self.theme, secondary=True)
        progress.grid(row=row, column=1, sticky="e", padx=(SECTION, 0), pady=(0, GAP))
        button = widgets.button(self.table, "", lambda: None)
        button.grid(row=row, column=2, sticky="ew", padx=(SECTION, 0), pady=(0, GAP))
        return text, progress, button

    @property
    def buttons(self) -> list[ttk.Button]:
        """Return the tasks' buttons, in order.

        Returns:
            One button per task.
        """
        return [button for _, _, button in self.rows]

    def close(self) -> None:
        """Close the window."""
        self.window.destroy()
