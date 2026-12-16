"""A window showing per-level statistics, with Reset."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import messagebox

from game import LevelStats, Stats
from generator import Level

from .darkmode import enable_dark_title_bar
from .theme import Theme

COLUMNS = (
    "Level",
    "Played",
    "Won",
    "Lost",
    "Abandoned",
    "Win %",
    "Streak",
    "Best streak",
    "Best time",
    "Assisted (won/played)",
)

NOTE = (
    "Abandoned: replaced by a new game after at least one cell was opened.\n"
    "Assisted: loaded from a save, or used a hint, auto step/play, the\n"
    "probability overlay or the proof view. Assisted games never set records."
)


def _confirm(question: str) -> bool:
    return bool(messagebox.askyesno("Reset statistics", question))


def row_values(level: Level, entry: LevelStats) -> tuple[str, ...]:
    """Format one level's statistics for the table.

    Args:
        level: Difficulty level.
        entry: Its statistics.

    Returns:
        One string per column.
    """
    rate = entry.win_rate
    best = entry.best_time
    return (
        level.value.title(),
        str(entry.played),
        str(entry.won),
        str(entry.lost),
        str(entry.abandoned),
        "-" if rate is None else f"{rate * 100:.0f}",
        str(entry.current_streak),
        str(entry.best_streak),
        "-" if best is None else f"{best:.1f} s",
        f"{entry.assisted_won}/{entry.assisted_played}",
    )


def open_stats_window(
    root: tk.Tk,
    theme: Theme,
    stats: Stats,
    on_reset: Callable[[], None],
    confirm: Callable[[str], bool] = _confirm,
) -> tk.Toplevel:
    """Open the statistics table.

    Args:
        root: Main window.
        theme: Colours.
        stats: Statistics to show.
        on_reset: Clears the statistics after the user confirms.
        confirm: Asks a yes/no question; a dialog by default.

    Returns:
        The new window.
    """
    window = tk.Toplevel(root)
    window.title("Statistics")
    window.configure(bg=theme.background)
    enable_dark_title_bar(window)
    table = tk.Frame(window, bg=theme.background)
    table.pack(padx=8, pady=8)

    def fill() -> None:
        for child in table.winfo_children():
            child.destroy()
        rows = [COLUMNS, *(row_values(lv, stats.level(lv)) for lv in Level)]
        for r, values in enumerate(rows):
            for c, value in enumerate(values):
                tk.Label(
                    table,
                    text=value,
                    bg=theme.background,
                    fg=theme.text,
                    font=("TkDefaultFont", 11, "bold" if r == 0 else "normal"),
                ).grid(row=r, column=c, padx=6, pady=2, sticky="e" if c else "w")

    def reset() -> None:
        if confirm("Clear all statistics and best times? This cannot be undone."):
            on_reset()
            fill()

    fill()
    tk.Label(
        window,
        text=NOTE,
        justify="left",
        bg=theme.background,
        fg=theme.text,
        font=("TkDefaultFont", 10),
    ).pack(padx=8, anchor="w")
    tk.Button(window, text="Reset…", command=reset).pack(pady=8)
    return window
