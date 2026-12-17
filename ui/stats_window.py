"""A window showing per-level statistics, with Reset."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from tkinter import messagebox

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


GOAL_KINDS = {
    "Win streak": GoalKind.WIN_STREAK,
    "Best time under (s)": GoalKind.BEST_TIME,
    "Wins": GoalKind.WINS,
}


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
    window = tk.Toplevel(root)
    window.title("Statistics")
    window.configure(bg=theme.background)
    enable_dark_title_bar(window)
    table = tk.Frame(window, bg=theme.background)
    table.pack(padx=8, pady=8)
    record_table = tk.Frame(window, bg=theme.background)
    record_table.pack(padx=8, pady=(0, 4), anchor="w")
    tk.Label(
        window,
        text=RECORDS_NOTE,
        justify="left",
        bg=theme.background,
        fg=theme.text,
        font=("TkDefaultFont", 10),
    ).pack(padx=8, pady=(0, 8), anchor="w")
    rating_table = tk.Frame(window, bg=theme.background)
    rating_table.pack(padx=8, pady=(0, 4), anchor="w")
    tk.Label(
        window,
        text=RATING_NOTE,
        justify="left",
        bg=theme.background,
        fg=theme.text,
        font=("TkDefaultFont", 10),
    ).pack(padx=8, anchor="w")
    if rating_chart is not None:
        tk.Button(window, text="Rating chart…", command=rating_chart).pack(
            padx=8, pady=(4, 0), anchor="w"
        )

    def fill_ratings() -> None:
        for child in rating_table.winfo_children():
            child.destroy()
        tk.Label(
            rating_table,
            text="Skill ratings",
            bg=theme.background,
            fg=theme.text,
            font=("TkDefaultFont", 11, "bold"),
        ).grid(row=0, column=0, sticky="w")
        for r, values in enumerate([RATING_COLUMNS, *ratings().rows()], start=1):
            for c, value in enumerate(values):
                tk.Label(
                    rating_table,
                    text=value,
                    bg=theme.background,
                    fg=theme.text,
                    font=("TkDefaultFont", 11, "bold" if r == 1 else "normal"),
                ).grid(row=r, column=c, padx=6, pady=2, sticky="e" if c else "w")

    def fill_records() -> None:
        for child in record_table.winfo_children():
            child.destroy()
        tk.Label(
            record_table,
            text="Records",
            bg=theme.background,
            fg=theme.text,
            font=("TkDefaultFont", 11, "bold"),
        ).grid(row=0, column=0, sticky="w")
        for r, values in enumerate([RECORD_COLUMNS, *records()], start=1):
            for c, value in enumerate(values):
                tk.Label(
                    record_table,
                    text=value,
                    bg=theme.background,
                    fg=theme.text,
                    font=("TkDefaultFont", 11, "bold" if r == 1 else "normal"),
                ).grid(row=r, column=c, padx=6, pady=2, sticky="e" if c else "w")

    def fill() -> None:
        for child in table.winfo_children():
            child.destroy()
        fill_records()
        fill_ratings()
        held = bests()
        means = efficiencies()
        rows = [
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
        ]
        for r, values in enumerate(rows):
            for c, value in enumerate(values):
                tk.Label(
                    table,
                    text=value,
                    bg=theme.background,
                    fg=theme.text,
                    font=("TkDefaultFont", 11, "bold" if r == 0 else "normal"),
                ).grid(row=r, column=c, padx=6, pady=2, sticky="e" if c else "w")

    goal_frame = tk.Frame(window, bg=theme.background)
    goal_frame.pack(padx=8, pady=(8, 0), fill="x")
    message = tk.StringVar()
    kind_var = tk.StringVar(value=next(iter(GOAL_KINDS)))
    level_var = tk.StringVar(value=Level.BEGINNER.value)
    target_var = tk.StringVar()

    def fill_goals() -> None:
        for child in goal_frame.winfo_children():
            child.destroy()
        tk.Label(
            goal_frame,
            text="Goals",
            bg=theme.background,
            fg=theme.text,
            font=("TkDefaultFont", 11, "bold"),
        ).grid(row=0, column=0, sticky="w")
        for r, goal in enumerate(goals.goals, start=1):
            result = progress(goal, stats)
            tk.Label(
                goal_frame,
                text=f"{goal.text}: {result.text}",
                bg=theme.background,
                fg=theme.text,
            ).grid(row=r, column=0, sticky="w", padx=6)
            tk.Button(
                goal_frame, text="Remove", command=partial(remove_goal, goal)
            ).grid(row=r, column=1, padx=6)

    def remove_goal(goal: Goal) -> None:
        goals.remove(goal)
        fill_goals()

    def add_goal() -> None:
        try:
            goal = parse_goal(
                GOAL_KINDS[kind_var.get()], Level(level_var.get()), target_var.get()
            )
            message.set("" if goals.add(goal) else "That goal is already set.")
        except ValueError as error:
            message.set(str(error))
        except OSError as error:
            message.set(f"Could not save the goal: {error}")
        fill_goals()

    adder = tk.Frame(window, bg=theme.background)
    adder.pack(padx=8, pady=(4, 0), anchor="w")
    tk.OptionMenu(adder, kind_var, *GOAL_KINDS).pack(side="left")
    tk.OptionMenu(adder, level_var, *(lv.value for lv in Level)).pack(side="left")
    tk.Entry(adder, textvariable=target_var, width=6).pack(side="left", padx=4)
    tk.Button(adder, text="Add goal", command=add_goal).pack(side="left")
    tk.Label(window, textvariable=message, bg=theme.background, fg=theme.text).pack(
        padx=8, anchor="w"
    )

    def reset() -> None:
        if confirm("Clear all statistics and best times? This cannot be undone."):
            on_reset()
            fill()
            fill_goals()

    fill()
    fill_goals()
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
