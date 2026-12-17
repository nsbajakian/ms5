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

from game.weekly import Task, WeekPlan

from .darkmode import enable_dark_title_bar
from .theme import Theme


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
        self.window = tk.Toplevel(root)
        self.window.title("This week")
        self.window.configure(bg=theme.background)
        enable_dark_title_bar(self.window)
        self.heading = tk.StringVar(master=self.window)
        self.focus = tk.StringVar(master=self.window)
        self.summary = tk.StringVar(master=self.window)
        self._label(self.window, self.heading, ("TkDefaultFont", 12, "bold"))
        self._label(self.window, self.focus)
        self.table = tk.Frame(self.window, bg=theme.background)
        self.table.pack(fill="x", padx=8, pady=4)
        self._label(self.window, self.summary)
        self.rows: list[tuple[tk.Label, tk.Label, tk.Button]] = []
        self.plan = plan()
        self.window.bind("<FocusIn>", self._focused)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.draw()

    def _label(
        self,
        parent: tk.Misc,
        variable: tk.StringVar,
        font: tuple[str, int, str] | tuple[str, int] = ("TkDefaultFont", 10),
    ) -> None:
        tk.Label(
            parent,
            textvariable=variable,
            justify="left",
            anchor="w",
            font=font,
            bg=self.theme.background,
            fg=self.theme.text,
        ).pack(fill="x", padx=8, pady=4)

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

    def _row(self, row: int) -> tuple[tk.Label, tk.Label, tk.Button]:
        labels = []
        for column in range(2):
            label = tk.Label(self.table, bg=self.theme.background, fg=self.theme.text)
            label.grid(row=row, column=column, padx=6, pady=2, sticky="w")
            labels.append(label)
        button = tk.Button(self.table)
        button.grid(row=row, column=2, padx=6, pady=2, sticky="w")
        return labels[0], labels[1], button

    @property
    def buttons(self) -> list[tk.Button]:
        """Return the tasks' buttons, in order.

        Returns:
            One button per task.
        """
        return [button for _, _, button in self.rows]

    def close(self) -> None:
        """Close the window."""
        self.window.destroy()
