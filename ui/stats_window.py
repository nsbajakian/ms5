"""A window showing per-level statistics, with Reset."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from tkinter import messagebox, ttk

from game import (
    Goal,
    GoalKind,
    GoalStore,
    LevelStats,
    Mode,
    PersonalBest,
    Stats,
    parse_goal,
    progress,
)
from game.mode_records import RECORD_COLUMNS
from game.rating import PAR, RATING_COLUMNS, Ratings
from generator import Level

from . import widgets
from .theme import GAP, PAD, Theme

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
    "Best splits 25/50/75%",
    "Efficiency",
    "Assisted (won/played)",
)

NOTE = (
    "Abandoned: replaced by a new game after at least one cell was opened.\n"
    "Efficiency: the fewest clicks that open every safe cell, over the clicks\n"
    "you made, averaged over your unassisted wins (above 100% when chords\n"
    "saved clicks).\n"
    "Assisted: loaded from a save, or used a hint, auto step/play, the\n"
    "probability overlay or the proof view. Assisted games never set records."
)

RECORDS_NOTE = (
    "Records of every mode, from unassisted games. Fewest clicks and best\n"
    "efficiency are over wins. No-flag wins: the longest run of wins without\n"
    "placing a flag, and the run you are on. Misclicks: losses you said were\n"
    "a slip of the hand; their losing move is not judged as a missed deduction."
)


RATING_NOTE = (
    "A rating per rule, from the deductions you found and missed in unassisted\n"
    f"games of every kind. Each rule starts at {PAR:.0f}, where you find half; at\n"
    "1900 you find about 9 in 10. Boards that needed the rule more count more."
)


GOAL_KINDS = (
    ("Win streak", GoalKind.WIN_STREAK),
    ("Best time under (s)", GoalKind.BEST_TIME),
    ("Wins", GoalKind.WINS),
)
LEVELS = tuple((level.value.title(), level) for level in Level)


def _confirm(question: str) -> bool:
    return bool(messagebox.askyesno("Reset statistics", question))


def splits_text(best: PersonalBest | None) -> str:
    """Format a best run's split times.

    Args:
        best: The level's best, if it has one.

    Returns:
        For example ``"6.1 / 14.0 / 27.5 s"``; ``-`` where unknown.
    """
    if best is None or all(split is None for split in best.splits):
        return "-"
    times = ("-" if s is None else f"{s:.1f}" for s in best.splits)
    return f"{' / '.join(times)} s"


def row_values(
    level: Level,
    entry: LevelStats,
    run: PersonalBest | None = None,
    efficiency: float | None = None,
) -> tuple[str, ...]:
    """Format one level's statistics for the table.

    Args:
        level: Difficulty level.
        entry: Its statistics.
        run: The level's personal best run, for its split times.
        efficiency: Mean efficiency of its unassisted wins, if known.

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
        splits_text(run),
        "-" if efficiency is None else f"{efficiency * 100:.0f}%",
        f"{entry.assisted_won}/{entry.assisted_played}",
    )


def open_stats_window(
    root: tk.Tk,
    theme: Theme,
    stats: Stats,
    goals: GoalStore,
    on_reset: Callable[[], None],
    confirm: Callable[[str], bool] = _confirm,
    bests: Callable[[], Mapping[str, PersonalBest]] = dict,
    efficiencies: Callable[[], Mapping[str, float]] = dict,
    ratings: Callable[[], Ratings] = Ratings,
    rating_chart: Callable[[], object] | None = None,
    records: Callable[[], Sequence[Sequence[str]]] = list,
) -> tk.Toplevel:
    """Open the statistics table.

    Args:
        root: Main window.
        theme: Colors.
        stats: Statistics to show.
        goals: The player's goals; added and removed here.
        on_reset: Clears the statistics after the user confirms.
        confirm: Asks a yes/no question; a dialog by default.
        bests: Gives the personal bests by mode key, read again each time
            the table is filled; none by default.
        efficiencies: Gives the mean efficiency by mode key, read the
            same way; none by default.
        ratings: Gives the skill ratings, read the same way; none by
            default.
        rating_chart: Opens the rating chart; without it there is no
            chart button.
        records: Gives one row of records per mode (``RECORD_COLUMNS``),
            read again each time the table is filled; none by default.

    Returns:
        The new window.
    """
    window = widgets.window(root, theme, "Statistics")
    message = tk.StringVar(window)
    target_var = tk.StringVar(window)

    def reset() -> None:
        if confirm("Clear all statistics and best times? This cannot be undone."):
            on_reset()
            fill()
            fill_goals()

    widgets.button_row(window, theme, [("Reset…", reset)], close=window.destroy)
    levels = widgets.section(window, theme, first=True)
    table = widgets.frame(levels, theme)
    table.pack(anchor="w")
    widgets.body_text(levels, theme, NOTE, secondary=True, wrap=0).pack_configure(
        pady=(GAP, 0)
    )
    records_section = widgets.section(window, theme, "Records")
    record_table = widgets.frame(records_section, theme)
    record_table.pack(anchor="w")
    widgets.body_text(
        records_section, theme, RECORDS_NOTE, secondary=True, wrap=0
    ).pack_configure(pady=(GAP, 0))
    ratings_section = widgets.section(window, theme, "Skill ratings")
    rating_table = widgets.frame(ratings_section, theme)
    rating_table.pack(anchor="w")
    widgets.body_text(
        ratings_section, theme, RATING_NOTE, secondary=True, wrap=0
    ).pack_configure(pady=(GAP, 0))
    if rating_chart is not None:
        widgets.button(ratings_section, "Rating chart…", rating_chart).pack(
            anchor="w", pady=(GAP, 0)
        )

    def fill() -> None:
        widgets.table(record_table, theme, [RECORD_COLUMNS, *records()])
        widgets.table(rating_table, theme, [RATING_COLUMNS, *ratings().rows()])
        held = bests()
        means = efficiencies()
        widgets.table(
            table,
            theme,
            [
                COLUMNS,
                *(
                    row_values(
                        lv,
                        stats.level(lv),
                        held.get(Mode.of_level(lv).key),
                        means.get(Mode.of_level(lv).key),
                    )
                    for lv in Level
                ),
            ],
        )

    goal_section = widgets.section(window, theme, "Goals")
    goal_list = widgets.frame(goal_section, theme)
    goal_list.pack(fill="x")

    def fill_goals() -> None:
        for child in goal_list.winfo_children():
            child.destroy()
        for r, goal in enumerate(goals.goals):
            result = progress(goal, stats)
            widgets.label(goal_list, theme, f"{goal.text}: {result.text}").grid(
                row=r, column=0, sticky="w", pady=(0, GAP)
            )
            widgets.button(goal_list, "Remove", partial(remove_goal, goal)).grid(
                row=r, column=1, sticky="w", padx=(PAD, 0), pady=(0, GAP)
            )

    def remove_goal(goal: Goal) -> None:
        goals.remove(goal)
        fill_goals()

    def add_goal() -> None:
        try:
            goal = parse_goal(kind.get(), level.get(), target_var.get())
            message.set("" if goals.add(goal) else "That goal is already set.")
        except ValueError as error:
            message.set(str(error))
        except OSError as error:
            message.set(f"Could not save the goal: {error}")
        fill_goals()

    adder = widgets.frame(goal_section, theme)
    adder.pack(anchor="w")
    kind = widgets.Choice(adder, GOAL_KINDS, GoalKind.WIN_STREAK)
    kind.widget.pack(side="left")
    level = widgets.Choice(adder, LEVELS, Level.BEGINNER)
    level.widget.pack(side="left", padx=(GAP, 0))
    ttk.Entry(adder, textvariable=target_var, width=6).pack(side="left", padx=GAP)
    widgets.button(adder, "Add goal", add_goal).pack(side="left")
    widgets.body_text(goal_section, theme, textvariable=message, secondary=True)
    fill()
    fill_goals()
    return window
