"""Tkinter front end: the main window, menus, input and background work.

All rules live in ``game``. Drawing is in ``board_view``, the top bar in
``status_bar``, hints and auto-play in ``assist``, the proof list in
``proof_window`` and save/open in ``files``; this module wires them up.
"""

from __future__ import annotations

import math
import os
import sys
import time
import tkinter as tk
import traceback
from collections.abc import Callable
from functools import partial
from pathlib import Path
from tkinter import messagebox, ttk
from types import TracebackType
from typing import Any

from analysis import Explanation
from game import (
    CURSOR_STEPS,
    Action,
    Click,
    Game,
    GameStatus,
    GoalStore,
    KeyboardCursor,
    MouseAction,
    MouseButton,
    MouseController,
    Session,
    Settings,
    SettingsStore,
    StatsRecorder,
    effective_numbers,
    export_history,
    goals_path,
    key_from_event,
    mean_efficiencies,
    settings_path,
)
from game.autosave import autosave_path
from game.crashlog import crash_log_path, record_crash
from game.custom import BoardLibrary, VerifiedBoard, boards_path
from game.editor import BoardEditor
from game.estimation import EstimateRunner, estimate_dealer
from game.lessons import LESSONS, Lesson, lesson_dealer, lesson_of
from game.practice_log import PracticeLog, PuzzleKind, practice_log_beside
from game.puzzles import PuzzleRunner, find_dealer, quiz_dealer
from game.rating import rate
from game.review import review_runner
from game.training import DRILLS
from game.weekly import Task, TaskKind, WeekPlan, weekly_plan
from generator import Generator, Level
from solver import Rule

from .assist import Assistant
from .board_view import CELL, BoardView
from .charts_window import ChartsWindow
from .code_window import CodeWindow
from .darkmode import enable_dark_title_bar
from .editor_window import EditorWindow
from .files import ask_export_path, ask_open_path, ask_save_path
from .ghost_strip import GhostStrip
from .lesson_window import LessonWindow
from .menus import SEPARATOR, Menu, MenuEntry, build_menu_bar, use_dark_menu
from .preferences_window import PreferencesWindow
from .probability_window import ProbabilityWindow
from .proof_graph import ProofGraphWindow
from .proof_window import open_proof_window
from .puzzle_window import PuzzleWindow
from .rating_window import RatingWindow
from .replay_window import ReplayWindow
from .scaling import (
    DEFAULT_ZOOM,
    ZOOM_LEVELS,
    cell_size,
    dpi_factor,
    enable_dpi_awareness,
    fit_cell,
    nearest_zoom,
)
from .sitting_window import SittingWindow
from .stats_window import open_stats_window
from .status_bar import StatusBar
from .style import install as install_style
from .theme import Theme
from .week_window import WeekWindow
from .whynot_window import WhyNotWindow

__all__ = ["CELL", "App", "Theme", "default_workers", "run"]

ASSIST_MENU = "Assist"
REPLAY_LABEL = "Replay analysis…"
GAME_MENU = "Game"
VIEW_MENU = "View"
UNDO_LABEL = "Undo losing move"
NO_CHORD_LABEL = "No chording"
HEX_LABEL = "Hex boards"
PAUSE_LABEL = "Pause"
NEW_GAME_LABEL = "New Game"
SAVE_LABEL = "Save…"
OPEN_LABEL = "Open…"
CODE_LABEL = "Board code…"
PREFERENCES_LABEL = "Preferences…"
PROBABILITY_LABEL = "Probability overlay"
HINT_LABEL = "Hint"
WHY_NOT_LABEL = "Why not?…"
AUTO_STEP_LABEL = "Auto step"
AUTO_PLAY_LABEL = "Auto play"
ZOOM_IN_LABEL = "Zoom In"
ZOOM_OUT_LABEL = "Zoom Out"
ZOOM_RESET_LABEL = "Actual Size"
# The menu entries that show a key: (menu, entry, action).
ACCELERATED = (
    (GAME_MENU, NEW_GAME_LABEL, Action.NEW_GAME),
    (GAME_MENU, UNDO_LABEL, Action.UNDO),
    (GAME_MENU, PAUSE_LABEL, Action.PAUSE),
    (GAME_MENU, SAVE_LABEL, Action.SAVE),
    (GAME_MENU, OPEN_LABEL, Action.OPEN_FILE),
    (ASSIST_MENU, PROBABILITY_LABEL, Action.PROBABILITY),
    (ASSIST_MENU, HINT_LABEL, Action.HINT),
    (ASSIST_MENU, WHY_NOT_LABEL, Action.WHY_NOT),
    (ASSIST_MENU, AUTO_STEP_LABEL, Action.AUTO_STEP),
    (ASSIST_MENU, AUTO_PLAY_LABEL, Action.AUTO_PLAY),
    (VIEW_MENU, ZOOM_IN_LABEL, Action.ZOOM_IN),
    (VIEW_MENU, ZOOM_OUT_LABEL, Action.ZOOM_OUT),
    (VIEW_MENU, ZOOM_RESET_LABEL, Action.ZOOM_RESET),
)
GHOST_LABEL = "Ghost of best run"
EFFECTIVE_LABEL = "Effective numbers"
CONFIRM_LABEL = "Confirm risky clicks"
FLAG_CHECK_LABEL = "Warn on wrong flags"
SITTING_LABEL = "Sitting summary…"
CHARTS_LABEL = "Charts…"
EDITOR_LABEL = "Board editor…"
TRAINING_MENU = "Training"
RECOMMENDED_LABEL = "Recommended drill"
LADDER_LABEL = "Climb the ladder"
FIND_LABEL = "Find the move…"
QUIZ_LABEL = "Flash quiz…"
REVIEW_LABEL = "Review due puzzles…"
ESTIMATE_LABEL = "Probability training…"
LESSONS_LABEL = "Lessons…"
WEEK_LABEL = "This week…"
SAVE_FAILED = "The settings could not be saved."
RISKY_QUESTION = "The cells you can see do not prove this click safe. Open it anyway?"
RESUME_QUESTION = "{offer}\n\nResume it? If you do not, it is recorded as abandoned."
PAUSED_COVER = "Paused\n\nClick the board or press {key} to resume."
ASSIST_TITLE = "Assisted game"
ASSIST_QUESTION = (
    "{name} marks this game as assisted. It is counted apart from your "
    "unassisted games and sets no best time, record or skill rating.\n\n"
    "Use it anyway? (Game > Preferences… can turn this question off.)"
)
POLL_MS = 30
# How long after losing the focus to look where it went: a dialog of the
# app's own takes it first, and must not pause the game.
FOCUS_CHECK_MS = 100
TICK_MS = 200


def _ask_risky(question: str) -> bool:
    return bool(messagebox.askyesno("Risky click", question))


def _show_error(title: str, text: str) -> None:
    messagebox.showerror(title, text)


def _ask_resume(question: str) -> bool:
    return bool(messagebox.askyesno("Unfinished game", question))


def _ask_misclick(question: str) -> bool:
    return bool(messagebox.askyesno("Misclick?", question))


def _ask_assist(question: str) -> bool:
    return bool(messagebox.askyesno(ASSIST_TITLE, question, icon="warning"))


class App:
    """Main window: board canvas, status bar and menus."""

    def __init__(
        self,
        theme: Theme | None = None,
        stats_path: Path | None = None,
        dark_menu: bool | None = None,
        ask_resume: Callable[[str], bool] = _ask_resume,
    ) -> None:
        """Build the window.

        Args:
            theme: Optional theme; defaults to the dark theme.
            stats_path: Statistics file; the per-user default (or
                ``MS5_STATS``) if omitted.
            dark_menu: Use the dark custom menu bar instead of native
                menus; by default only on Windows.
            ask_resume: Asks whether to resume the game an earlier run
                left unfinished; a dialog by default. It is asked once
                the window is up.
        """
        self.theme = theme or Theme()
        enable_dpi_awareness()
        self.root = tk.Tk()
        install_style(self.root, self.theme)
        self.root.title(self.theme.title)
        self.root.configure(bg=self.theme.background)
        self.root.resizable(False, False)
        # One shared generator. Its worker processes warm up on a thread
        # of their own; a first click before they are ready generates in
        # this process instead of waiting (the board is the same).
        generator = Generator(workers=default_workers())
        generator.start(background=True)
        # The game flow and its background work; this class draws it.
        recorder = StatsRecorder(stats_path)
        self.session = Session(
            generator,
            recorder,
            say=lambda text: self.say(text),
            autosave=autosave_path(recorder.path),
        )
        # Errors in Tk callbacks go to the crash log; a windowed build has
        # no console to print them on.
        self.crash_log = crash_log_path(recorder.path)
        self._crash_shown = False
        self.show_error: Callable[[str, str], None] = _show_error
        self.root.report_callback_exception = self._report_error
        self.ask_resume = ask_resume
        self.goals = GoalStore(goals_path(self.session.stats.path))
        # Puzzle attempts, kept beside the history; never in the statistics.
        self.practice: PracticeLog = practice_log_beside(
            self.session.stats.history.directory
        )
        # Custom boards from the editor, by name.
        self.boards = BoardLibrary(boards_path(self.session.stats.path))
        self.editors: list[EditorWindow] = []
        self.puzzle_windows: list[PuzzleWindow] = []
        self.probability_windows: list[ProbabilityWindow] = []
        # The game last drawn: a different one resets the view.
        self._shown: Game | None = None
        self._polling = False
        self.dpi = dpi_factor(self.root)
        self.settings_store = SettingsStore(settings_path(self.session.stats.path))
        settings = self.settings_store.settings
        self.zoom_index = nearest_zoom(settings.zoom)
        self.keyboard = KeyboardCursor()
        self.mouse = MouseController(settings.mouse)
        # Set while the left button is down as a Ctrl-click (a right click).
        self._ctrl_click = False
        self.preferences: PreferencesWindow | None = None

        # Packing order sets the layout: bar, board, explanation panel.
        self.status_bar = StatusBar(
            self.root, self.theme, self.new_game, self.undo, self.toggle_pause
        )
        self.ghost_strip = GhostStrip(self.root, self.theme, self.status_bar.frame)
        self.board_view = BoardView(
            self.root, self.theme, cell_size(self.dpi, self.zoom_index)
        )
        self.assist = Assistant(
            self.root,
            self.theme,
            self.session,
            lambda: self.draw(keep_highlight=True),
        )
        right = "2" if sys.platform == "darwin" else "3"
        self.canvas.bind("<ButtonPress-1>", partial(self._on_press, MouseButton.LEFT))
        self.canvas.bind("<Control-ButtonPress-1>", self._on_ctrl_press)
        self.canvas.bind("<ButtonRelease-1>", self._on_left_release)
        self.canvas.bind(
            f"<ButtonPress-{right}>", partial(self._on_press, MouseButton.RIGHT)
        )
        self.canvas.bind(
            f"<ButtonRelease-{right}>", partial(self._on_release, MouseButton.RIGHT)
        )
        # Tk numbers the middle button 3 on macOS and 2 elsewhere.
        middle = "3" if sys.platform == "darwin" else "2"
        self.canvas.bind(
            f"<ButtonPress-{middle}>", partial(self._on_press, MouseButton.MIDDLE)
        )
        self.canvas.bind("<Motion>", self.on_motion)
        # A button released while another window had the focus never ends.
        # Losing the focus, or being minimized, may also pause the game.
        self.root.bind("<FocusOut>", self._on_focus_out)
        self.root.bind("<Unmap>", self._on_unmap)

        # The overlay's menu check mark; ``draw`` passes it to the session.
        self.show_probability = tk.BooleanVar(value=False)
        # Practice: ask before opening a cell the view does not prove safe.
        self.confirm_risky = tk.BooleanVar(value=False)
        # View: race the best run of the level (not an assist).
        self.show_ghost = tk.BooleanVar(value=settings.show_ghost)
        # View: each number minus its adjacent flags (not an assist).
        self.show_effective = tk.BooleanVar(value=settings.effective_numbers)
        # Assist: outline flags the opened numbers disprove; not saved.
        self.warn_flags = tk.BooleanVar(value=False)
        # Game > Pause's check mark, kept in step with the session.
        self.paused = tk.BooleanVar(value=False)
        # Game > No chording's check mark, kept in step with the session.
        self.no_chord = tk.BooleanVar(value=False)
        self.hex_boards = tk.BooleanVar(value=False)
        self.ask_risky: Callable[[str], bool] = _ask_risky
        # Asks before an assist first marks the game; replaced in tests.
        self.ask_assist: Callable[[str], bool] = _ask_assist
        # Asks whether a suspect losing click was a misclick.
        self.ask_misclick: Callable[[str], bool] = _ask_misclick
        # The canvas position of the last mouse press or release.
        self._pointer: tuple[int, int] | None = None
        self.menu_bar = build_menu_bar(
            self.root,
            self.theme,
            self._menus(),
            dark=use_dark_menu() if dark_menu is None else dark_menu,
            before=self.status_bar.frame,
        )
        self._actions = self._action_table()
        self.root.bind("<Key>", self.on_key)
        enable_dark_title_bar(self.root)
        # Every way out (window close button, Game > Quit, and on macOS
        # Cmd+Q / the app menu's Quit, which go through Tcl's exit and
        # would skip run()'s cleanup) closes the worker pool first.
        self._closed = False
        # The summary shown on quit; set once it has been shown.
        self.sitting_window: SittingWindow | None = None
        self.root.protocol("WM_DELETE_WINDOW", self.shutdown)
        if sys.platform == "darwin":
            self.root.createcommand("tk::mac::Quit", self.shutdown)
            self.root.createcommand("tk::mac::ShowPreferences", self.show_preferences)
        self.draw()
        self.root.after(TICK_MS, self._tick)
        self.root.after_idle(self.offer_resume)

    # Widgets and state owned by components, exposed for callers and the
    # smoke test.

    @property
    def game(self) -> Game:
        """Return the session's current game.

        Returns:
            Game.
        """
        return self.session.game

    @property
    def canvas(self) -> tk.Canvas:
        """Return the board canvas.

        Returns:
            Canvas.
        """
        return self.board_view.canvas

    @property
    def explanation(self) -> tk.Text:
        """Return the explanation panel.

        Returns:
            Text widget.
        """
        return self.assist.panel

    @property
    def restart_button(self) -> ttk.Button:
        """Return the Restart button.

        Returns:
            Button, packed only after a loss.
        """
        return self.status_bar.restart_button

    @property
    def undo_button(self) -> ttk.Button:
        """Return the Undo button.

        Returns:
            Button, packed only after a loss that can be undone.
        """
        return self.status_bar.undo_button

    @property
    def status(self) -> tk.StringVar:
        """Return the status-bar text variable.

        Returns:
            String variable.
        """
        return self.status_bar.text

    @property
    def highlight(self) -> Explanation | None:
        """Return the deduction currently outlined on the board.

        Returns:
            Explanation or None.
        """
        return self.assist.highlight

    @highlight.setter
    def highlight(self, item: Explanation | None) -> None:
        """Set the deduction to outline."""
        self.assist.highlight = item

    @property
    def autoplay(self) -> bool:
        """Return whether auto-play is running.

        Returns:
            True while auto-play runs.
        """
        return self.assist.autoplay

    @autoplay.setter
    def autoplay(self, running: bool) -> None:
        """Start or stop auto-play without scheduling a step."""
        self.assist.autoplay = running

    def _menus(self) -> list[Menu]:
        game = [
            MenuEntry(NEW_GAME_LABEL, self.new_game, self._key(Action.NEW_GAME)),
            SEPARATOR,
        ]
        game += [
            MenuEntry(f"New {level.value.title()}", partial(self.new_game, level))
            for level in Level
        ]
        game += [
            MenuEntry(NO_CHORD_LABEL, self._no_chord_changed, variable=self.no_chord),
            MenuEntry(HEX_LABEL, self._hex_changed, variable=self.hex_boards),
            MenuEntry(EDITOR_LABEL, self.show_editor),
            SEPARATOR,
            MenuEntry(UNDO_LABEL, self.undo, self._key(Action.UNDO), enabled=False),
            MenuEntry(
                PAUSE_LABEL,
                self.toggle_pause,
                self._key(Action.PAUSE),
                variable=self.paused,
            ),
            MenuEntry(SAVE_LABEL, self.save_dialog, self._key(Action.SAVE)),
            MenuEntry(OPEN_LABEL, self.open_dialog, self._key(Action.OPEN_FILE)),
            MenuEntry(CODE_LABEL, self.show_code),
            MenuEntry("Statistics…", self.show_stats),
            MenuEntry("Export history…", self.export_history),
            MenuEntry(SITTING_LABEL, self.show_sitting),
            MenuEntry(CHARTS_LABEL, self.show_charts),
            SEPARATOR,
            MenuEntry(PREFERENCES_LABEL, self.show_preferences),
            MenuEntry("Quit", self.shutdown),
        ]
        assist = [
            MenuEntry(
                PROBABILITY_LABEL,
                self._probability_changed,
                self._key(Action.PROBABILITY),
                variable=self.show_probability,
            ),
            MenuEntry(
                CONFIRM_LABEL,
                partial(
                    self._assist_switched, self.confirm_risky, "Confirm risky clicks"
                ),
                variable=self.confirm_risky,
            ),
            MenuEntry(
                FLAG_CHECK_LABEL,
                partial(self._assist_switched, self.warn_flags, "Warn on wrong flags"),
                variable=self.warn_flags,
            ),
            SEPARATOR,
            MenuEntry(HINT_LABEL, self.show_hint, self._key(Action.HINT)),
            MenuEntry(WHY_NOT_LABEL, self.ask_why_not, self._key(Action.WHY_NOT)),
            MenuEntry(AUTO_STEP_LABEL, self.auto_step, self._key(Action.AUTO_STEP)),
            MenuEntry(
                AUTO_PLAY_LABEL, self.toggle_autoplay, self._key(Action.AUTO_PLAY)
            ),
            MenuEntry("Show proof…", self.show_proof),
            MenuEntry("Proof graph…", self.show_proof_graph),
            # Enabled only once the game is over, so it cannot give hints.
            MenuEntry(REPLAY_LABEL, self.show_replay, enabled=False),
        ]
        view = [
            MenuEntry(ZOOM_IN_LABEL, self.zoom_in, self._key(Action.ZOOM_IN)),
            MenuEntry(ZOOM_OUT_LABEL, self.zoom_out, self._key(Action.ZOOM_OUT)),
            MenuEntry(ZOOM_RESET_LABEL, self.reset_zoom, self._key(Action.ZOOM_RESET)),
            SEPARATOR,
            MenuEntry(GHOST_LABEL, self._ghost_changed, variable=self.show_ghost),
            MenuEntry(
                EFFECTIVE_LABEL, self._effective_changed, variable=self.show_effective
            ),
        ]
        training = [
            MenuEntry(WEEK_LABEL, self.show_week),
            MenuEntry(LESSONS_LABEL, self.show_lessons),
            SEPARATOR,
            MenuEntry(RECOMMENDED_LABEL, self.start_recommended),
            SEPARATOR,
            *(
                MenuEntry(drill.label, partial(self.start_drill, rule))
                for rule, drill in DRILLS.items()
            ),
            SEPARATOR,
            MenuEntry(LADDER_LABEL, self.start_ladder),
            SEPARATOR,
            MenuEntry(FIND_LABEL, self.show_find),
            MenuEntry(QUIZ_LABEL, self.show_quiz),
            MenuEntry(ESTIMATE_LABEL, self.show_estimates),
            MenuEntry(REVIEW_LABEL, self.show_review),
        ]
        return [
            Menu(GAME_MENU, game),
            Menu(TRAINING_MENU, training),
            Menu(ASSIST_MENU, assist),
            Menu(VIEW_MENU, view),
        ]

    def _key(self, action: Action) -> str:
        # The text a menu shows for an action's main key.
        return self.settings.bindings.label(action)

    def _action_table(self) -> dict[Action, Callable[[], object]]:
        table: dict[Action, Callable[[], object]] = {
            Action.NEW_GAME: self.new_game,
            Action.UNDO: self.undo,
            Action.SAVE: self.save_dialog,
            Action.OPEN_FILE: self.open_dialog,
            Action.HINT: self.show_hint,
            Action.WHY_NOT: self.ask_why_not,
            Action.PAUSE: self.toggle_pause,
            Action.PROBABILITY: self.toggle_probability,
            Action.AUTO_STEP: self.auto_step,
            Action.AUTO_PLAY: self.toggle_autoplay,
            Action.OPEN_CELL: self.activate_cursor,
            Action.FLAG_CELL: self.flag_cursor,
            Action.MARK_CELL: self.mark_cursor,
            Action.ZOOM_IN: self.zoom_in,
            Action.ZOOM_OUT: self.zoom_out,
            Action.ZOOM_RESET: self.reset_zoom,
        }
        for action, (dx, dy) in CURSOR_STEPS.items():
            table[action] = partial(self.move_cursor, dx, dy)
        return table

    @property
    def settings(self) -> Settings:
        """Return the current settings.

        Returns:
            Settings.
        """
        return self.settings_store.settings

    def on_key(self, event: Any) -> None:
        """Run the action bound to a key press, if any.

        Args:
            event: Key event; ``keysym`` and ``state`` are read.
        """
        spec = key_from_event(event.keysym, int(event.state))
        action = None if spec is None else self.settings.bindings.action_for(spec)
        if action is not None:
            self._actions[action]()

    def apply_settings(self, settings: Settings) -> bool:
        """Make new settings current, save them and apply them.

        Args:
            settings: The new settings.

        Returns:
            False when they could not be saved; they still apply.
        """
        saved = self.settings_store.update(settings)
        self.mouse.set_options(settings.mouse)
        for menu, entry, action in ACCELERATED:
            self.menu_bar.set_accelerator(menu, entry, self._key(action))
        if not saved:
            self.say(SAVE_FAILED)
        return saved

    def show_preferences(self) -> PreferencesWindow:
        """Open the Preferences window, or raise it if it is open.

        Returns:
            The window.
        """
        if self.preferences is not None:
            self.preferences.window.lift()
            return self.preferences
        self.preferences = PreferencesWindow(
            self.root,
            self.theme,
            lambda: self.settings,
            self.apply_settings,
            self._preferences_closed,
        )
        return self.preferences

    def _preferences_closed(self) -> None:
        self.preferences = None

    # Assist and file actions, kept on App as the public surface.

    def say(self, text: str) -> None:
        """Show text in the explanation panel.

        Args:
            text: Text to show.
        """
        self.assist.say(text)

    def allow_assist(self, name: str, before_start: bool = False) -> bool:
        """Return whether to go ahead with an assist, asking when it counts.

        The player is asked only when the assist would first mark the game
        as assisted (``Session.would_mark_assisted``) and Preferences has
        the question on.

        Args:
            name: The assist, as the question names it.
            before_start: The assist keeps working once turned on, so it
                counts before the first click too.

        Returns:
            True to use the assist.
        """
        if not self.settings.confirm_assists:
            return True
        if not self.session.would_mark_assisted(before_start):
            return True
        return self.ask_assist(ASSIST_QUESTION.format(name=name))

    def _assist_switched(self, variable: tk.BooleanVar, name: str) -> None:
        # A check that was just turned on is turned off again if the
        # player declines; turning one off needs no question.
        if variable.get() and not self.allow_assist(name, before_start=True):
            variable.set(False)
        self.draw()

    def _probability_changed(self) -> None:
        self._assist_switched(self.show_probability, "The probability overlay")

    def toggle_probability(self) -> None:
        """Turn the probability overlay on or off."""
        self.show_probability.set(not self.show_probability.get())
        self._probability_changed()

    def show_hint(self) -> None:
        """Highlight and explain the next deduction."""
        if self.allow_assist("A hint"):
            self.assist.show_hint()

    def ask_why_not(self) -> None:
        """Answer "why not?" for the next cell picked."""
        if self.allow_assist("Why not?"):
            self.session.ask_why_not()

    def answer_why_not(self, cell: int) -> WhyNotWindow | None:
        """Explain why a cell can or cannot be decided.

        A cell the solver decides is highlighted on the board like a
        hint; otherwise a window shows the answer and its two layouts.

        Args:
            cell: The cell asked about.

        Returns:
            The window, or None when the answer is on the board or there
            is none.
        """
        answer = self.session.why_not(cell)
        if answer is None:
            return None
        result, state = answer
        self.draw()
        if result.explanation is not None:
            self.assist.highlight = result.explanation
            self.say(result.text(state))
            self.draw(keep_highlight=True)
            return None
        return WhyNotWindow(
            self.root, self.theme, result, state, self.board_view.cell_size
        )

    def auto_step(self) -> None:
        """Play the next deduction."""
        if self.allow_assist("Auto step"):
            self.assist.auto_step()

    def toggle_autoplay(self) -> None:
        """Start or stop playing deductions automatically."""
        if self.autoplay or self.allow_assist("Auto play"):
            self.assist.toggle_autoplay()

    def show_stats(self, confirm: Callable[[str], bool] | None = None) -> tk.Toplevel:
        """Open the statistics window.

        Args:
            confirm: Answers Reset's confirmation; a dialog if omitted.

        Returns:
            The window.
        """
        stats = self.session.stats
        if confirm is None:
            return open_stats_window(
                self.root,
                self.theme,
                stats.stats,
                self.goals,
                stats.reset,
                bests=lambda: stats.bests.bests(),
                efficiencies=lambda: mean_efficiencies(stats.history.records()),
                ratings=lambda: rate(stats.history.records()),
                rating_chart=self.show_ratings,
                records=lambda: stats.records.rows(),
            )
        return open_stats_window(
            self.root,
            self.theme,
            stats.stats,
            self.goals,
            stats.reset,
            confirm,
            lambda: stats.bests.bests(),
            lambda: mean_efficiencies(stats.history.records()),
            lambda: rate(stats.history.records()),
            self.show_ratings,
            lambda: stats.records.rows(),
        )

    def show_ratings(self) -> RatingWindow:
        """Open the chart of each rule's skill rating.

        Returns:
            The window.
        """
        return RatingWindow(self.root, self.theme, self.session.stats.history.records)

    def export_history(self, path: Path | None = None) -> None:
        """Write the game history to a CSV file and say how it went.

        Args:
            path: Destination; a dialog asks if omitted.
        """
        path = path or ask_export_path(self.root)
        if path is not None:
            self.say(export_history(self.session.stats.history, path))

    def show_sitting(self) -> SittingWindow:
        """Open the summary of the games played since the app started.

        Returns:
            The window.
        """
        return SittingWindow(self.root, self.theme, self.session.skills.sitting)

    def show_charts(self) -> ChartsWindow:
        """Open the charts of the game history.

        Returns:
            The window.
        """
        return ChartsWindow(self.root, self.theme, self.session.stats.history.records)

    def show_editor(self) -> EditorWindow:
        """Open the board editor.

        Returns:
            The window.
        """
        window = EditorWindow(
            self.root,
            self.theme,
            BoardEditor(self.boards),
            self.board_view.cell_size,
            self.start_custom,
        )
        self.editors = [w for w in self.editors if w.window.winfo_exists()] + [window]
        return window

    def start_custom(self, verified: VerifiedBoard) -> None:
        """Play a no-guess board from the editor as a custom game.

        Args:
            verified: The board and its proof.
        """
        if self.session.start_custom(verified):
            self.draw()

    def _runner(self, level: Level | None) -> PuzzleRunner:
        if level is None:
            records = self.session.stats.history.records
            deal = find_dealer(records, self.practice)
            return PuzzleRunner(PuzzleKind.FIND, deal, self.practice)
        return PuzzleRunner(PuzzleKind.QUIZ, quiz_dealer(level), self.practice)

    def _review_runner(self, _level: Level | None) -> PuzzleRunner:
        return review_runner(self.practice)

    def _open_puzzles(
        self,
        level: Level | None,
        make: Callable[[Level | None], PuzzleRunner] | None = None,
    ) -> PuzzleWindow:
        window = PuzzleWindow(
            self.root,
            self.theme,
            make or self._runner,
            self.board_view.cell_size,
            level,
        )
        self.puzzle_windows = [
            w for w in self.puzzle_windows if w.window.winfo_exists()
        ] + [window]
        return window

    def show_find(self) -> PuzzleWindow:
        """Open the puzzles made from your own missed chances.

        Returns:
            The window.
        """
        return self._open_puzzles(None)

    def show_quiz(self) -> PuzzleWindow:
        """Open the flash quiz at the current level.

        Returns:
            The window.
        """
        return self._open_puzzles(self.session.level)

    def show_review(self) -> PuzzleWindow:
        """Open the puzzles that are due for review.

        Returns:
            The window.
        """
        return self._open_puzzles(None, self._review_runner)

    def show_lessons(self) -> LessonWindow:
        """Open the lessons, one per rule, with the pattern library.

        Returns:
            The window.
        """
        return LessonWindow(
            self.root,
            self.theme,
            self.practice.attempts,
            self.show_lesson_puzzles,
            lambda lesson: self.start_drill(lesson.rule),
            self.board_view.cell_size,
        )

    def week_plan(self) -> WeekPlan:
        """Build this week's plan from the history and the practice log.

        Returns:
            The plan, with its progress so far.
        """
        return weekly_plan(
            self.session.stats.history.records(), self.practice.attempts(), time.time()
        )

    def show_week(self) -> WeekWindow:
        """Open this week's plan.

        Returns:
            The window.
        """
        return WeekWindow(self.root, self.theme, self.week_plan, self.start_task)

    def start_task(self, task: Task) -> object:
        """Start one of the week's tasks.

        Args:
            task: The task.

        Returns:
            The window it opened, or None when it started a game.
        """
        match task.kind:
            case TaskKind.DRILL:
                assert task.rule is not None
                self.start_drill(task.rule)
            case TaskKind.LESSON:
                assert task.rule is not None
                window = self.show_lessons()
                window.choose(LESSONS.index(lesson_of(task.rule)))
                return window
            case TaskKind.PUZZLES:
                assert task.rule is not None
                return self.show_lesson_puzzles(lesson_of(task.rule))
            case TaskKind.REVIEW:
                return self.show_review()
            case TaskKind.LEVEL:
                self.new_game(task.level)
        return None

    def show_lesson_puzzles(self, lesson: Lesson) -> PuzzleWindow:
        """Open a lesson's puzzles.

        Args:
            lesson: The lesson.

        Returns:
            The window.
        """

        def make(_level: Level | None) -> PuzzleRunner:
            return PuzzleRunner(PuzzleKind.LESSON, lesson_dealer(lesson), self.practice)

        return self._open_puzzles(None, make)

    def _estimate_runner(self, level: Level) -> EstimateRunner:
        return EstimateRunner(estimate_dealer(level), self.practice)

    def show_estimates(self) -> ProbabilityWindow:
        """Open probability training at the current level.

        Returns:
            The window.
        """
        window = ProbabilityWindow(
            self.root,
            self.theme,
            self._estimate_runner,
            self.practice.attempts,
            self.board_view.cell_size,
            self.session.level,
        )
        self.probability_windows = [
            w for w in self.probability_windows if w.window.winfo_exists()
        ] + [window]
        return window

    def show_proof(self) -> None:
        """Open a window listing the published proof, step by step."""
        if not self.allow_assist("The proof"):
            return
        proof = self.session.proof()
        if proof is not None:
            open_proof_window(
                self.root, self.theme, self.game.grid, proof, self.assist.show
            )

    def show_proof_graph(self) -> ProofGraphWindow | None:
        """Open a window drawing the published proof as a dependency graph.

        Returns:
            The graph window, or None before the first click or when the
            player declines.
        """
        if not self.allow_assist("The proof graph"):
            return None
        proof = self.session.proof()
        if proof is None:
            return None
        return ProofGraphWindow(
            self.root, self.theme, self.game.grid, proof, self.assist.show
        )

    def show_replay(self) -> ReplayWindow | None:
        """Open the replay analysis of the finished game.

        Returns:
            The replay window, or None when replay is not available.
        """
        game = self.session.replay()
        if game is None:
            return None
        return ReplayWindow(self.root, self.theme, game, self.board_view.cell_size)

    def _sync_menus(self) -> None:
        ready = self.session.replay_ready
        self.menu_bar.set_enabled(ASSIST_MENU, REPLAY_LABEL, ready)
        self.menu_bar.set_enabled(GAME_MENU, UNDO_LABEL, self.session.can_undo)

    def save_dialog(self) -> None:
        """Ask for a file name and save the game there.

        Before the first click no dialog opens: the panel says why.
        """
        if self.session.busy:
            return
        if self.game.generated is None:
            self.session.save(None)
            return
        path = ask_save_path(self.root)
        if path is not None:
            self.session.save(path)

    def save_to(self, path: Path | None) -> bool:
        """Save the game, reporting problems in the explanation panel.

        Args:
            path: Destination file; None only checks that saving is
                possible.

        Returns:
            True when the game was written.
        """
        return self.session.save(path)

    def open_dialog(self) -> None:
        """Ask for a save file and load it."""
        if self.session.busy:
            return
        path = ask_open_path(self.root)
        if path is not None:
            self.load_from(path)

    def load_from(self, path: Path) -> None:
        """Load a saved game in the background.

        Args:
            path: Save file.
        """
        if self.session.load(path):
            self._watch()

    def show_code(self) -> CodeWindow:
        """Open the board code window.

        Returns:
            The window.
        """
        game = self.session.game
        code = None
        if game.generated is not None or game.custom is not None:
            code = self.session.board_code()
        return CodeWindow(self.root, self.theme, code, self.open_code)

    def open_code(self, text: str) -> bool:
        """Play the board a code names.

        Args:
            text: The code, as pasted.

        Returns:
            True when it was accepted.
        """
        if not self.session.open_code(text, self.boards.keep):
            return False
        if self.session.busy:
            self._watch()
        else:
            self.draw()
        return True

    def _ghost_changed(self) -> None:
        if not self.settings_store.change(show_ghost=self.show_ghost.get()):
            self.say(SAVE_FAILED)
        self._show_status()

    def _effective_changed(self) -> None:
        if not self.settings_store.change(effective_numbers=self.show_effective.get()):
            self.say(SAVE_FAILED)
        self.draw(keep_highlight=True)

    # Games and background work.

    def _show_new_game(self) -> None:
        # A new or loaded game: stop auto-play, hide the cursor, resize.
        self._shown = self.game
        course = self.session.course
        title = self.theme.title
        self.root.title(f"{title}: {course}" if course else title)
        self.autoplay = False
        self.keyboard.hide()
        self._fit_board()

    # Scaling and zoom.

    def _fit_board(self) -> None:
        grid = self.game.grid
        screen = (self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        wanted = cell_size(self.dpi, self.zoom_index)
        size = fit_cell(wanted, grid.width, grid.height, screen)
        self.board_view.set_cell_size(size, grid)
        # The canvas has 8 pixels of padding on each side, like the bars.
        width = math.ceil(self.board_view.extent(grid)[0]) + 16
        self.status_bar.set_width(width)
        self.ghost_strip.set_width(width)

    def set_zoom(self, index: int) -> None:
        """Set the zoom level and redraw.

        Args:
            index: Index into the zoom levels; clamped to the valid range.
        """
        index = max(0, min(index, len(ZOOM_LEVELS) - 1))
        if index != self.zoom_index and not self.settings_store.change(
            zoom=ZOOM_LEVELS[index]
        ):
            self.say(SAVE_FAILED)
        self.zoom_index = index
        self._fit_board()
        self.draw(keep_highlight=True)

    def zoom_in(self) -> None:
        """Make cells bigger, up to the largest zoom level."""
        self.set_zoom(self.zoom_index + 1)

    def zoom_out(self) -> None:
        """Make cells smaller, down to the smallest zoom level."""
        self.set_zoom(self.zoom_index - 1)

    def reset_zoom(self) -> None:
        """Return to 100% zoom."""
        self.set_zoom(DEFAULT_ZOOM)

    def refresh_scaling(self) -> None:
        """Re-read the screen's DPI (``tk scaling``) and resize the board."""
        self.dpi = dpi_factor(self.root)
        self.set_zoom(self.zoom_index)

    def _watch(self) -> None:
        # Show what the session is busy with and poll until it is done.
        self.status_bar.message(self.session.status_text())
        if not self._polling:
            self._polling = True
            self.root.after(POLL_MS, self._poll)

    def _poll(self) -> None:
        if self.session.poll():
            self._polling = False
            self.draw(keep_highlight=True)
        elif self.session.busy:
            self.root.after(POLL_MS, self._poll)
        else:
            self._polling = False

    def new_game(self, level: Level | None = None) -> None:
        """Start a fresh game.

        Ignored while background work is pending.

        Args:
            level: Difficulty level; the current one if omitted.
        """
        if self.session.new_game(level):
            self.draw()

    def set_no_chord(self, on: bool) -> None:
        """Play level games with chording off or on, starting one now.

        Ignored while background work is pending.

        Args:
            on: True to turn chording off.
        """
        self.session.set_no_chord(on)
        self.draw()

    def _no_chord_changed(self) -> None:
        self.set_no_chord(self.no_chord.get())

    def set_hex(self, on: bool) -> None:
        """Play level games on hex boards or square ones, starting one now.

        Ignored while background work is pending.

        Args:
            on: True for hex boards.
        """
        self.session.set_hex(on)
        self.draw()

    def _hex_changed(self) -> None:
        self.set_hex(self.hex_boards.get())

    def start_drill(self, rule: Rule) -> None:
        """Play drill boards that need one rule.

        Args:
            rule: The rule to practice.
        """
        if self.session.start_drill(rule):
            self.draw()

    def start_recommended(self) -> None:
        """Play the drill for the rule missed most often lately."""
        if self.session.start_recommended():
            self.draw()

    def start_ladder(self) -> None:
        """Play the ladder from the current rung."""
        if self.session.start_ladder():
            self.draw()

    def undo(self) -> None:
        """Take back the losing move; ignored when there is none."""
        if self.session.undo():
            self.draw()

    # Input.

    def cell_at(self, event: tk.Event[tk.Canvas]) -> int | None:
        """Map a mouse event to a cell.

        Args:
            event: Mouse event.

        Returns:
            Cell id, or None outside the grid.
        """
        return self.board_view.cell_at(event.x, event.y, self.game.grid)

    def press(self, button: MouseButton, event: tk.Event[tk.Canvas]) -> None:
        """Handle a mouse button going down; the mouse settings decide what it does.

        Args:
            button: The physical button.
            event: Mouse event.
        """
        if self.session.paused:
            # A click on the cover resumes; it plays nothing.
            self.toggle_pause()
            return
        self._hide_cursor()
        self._pointer = (event.x, event.y)
        cell = self.cell_at(event)
        opened = cell is not None and cell in self.game.revealed
        self._perform(self.mouse.press(button, cell, opened))

    def release(self, button: MouseButton, event: tk.Event[tk.Canvas]) -> None:
        """Handle a mouse button coming up.

        Args:
            button: The physical button.
            event: Mouse event.
        """
        self._pointer = (event.x, event.y)
        self._perform(self.mouse.release(button, self.cell_at(event)))

    def _perform(self, click: Click | None) -> None:
        if click is None:
            return
        if click.action is MouseAction.FLAG:
            self.flag_cell(click.cell)
        elif click.action is MouseAction.CYCLE:
            self.cycle_cell(click.cell)
        elif click.action is MouseAction.MARK:
            self.mark_cell(click.cell)
        else:
            # Opening a number chords it, so a chord is an open.
            where = None
            if self._pointer is not None:
                x, y = self._pointer
                where = self.board_view.where_in(x, y, click.cell, self.game.grid)
            self.open_cell(click.cell, where)

    def _on_press(self, button: MouseButton, event: tk.Event[tk.Canvas]) -> None:
        self.press(button, event)

    def _on_release(self, button: MouseButton, event: tk.Event[tk.Canvas]) -> None:
        self.release(button, event)

    def _on_ctrl_press(self, event: tk.Event[tk.Canvas]) -> None:
        # Ctrl-click is a right click, whichever button the keys then lift.
        self._ctrl_click = True
        self.press(MouseButton.RIGHT, event)

    def _on_left_release(self, event: tk.Event[tk.Canvas]) -> None:
        button = MouseButton.RIGHT if self._ctrl_click else MouseButton.LEFT
        self._ctrl_click = False
        self.release(button, event)

    def _on_focus_out(self, event: tk.Event[tk.Misc]) -> None:
        if event.widget is self.root:
            self._ctrl_click = False
            self.mouse.cancel()
        if self.settings.pause_on_focus_loss:
            self.root.after(FOCUS_CHECK_MS, self._pause_if_away)

    def _on_unmap(self, event: tk.Event[tk.Misc]) -> None:
        # Children unmapping (a button hidden) reach this binding too.
        if event.widget is self.root and self.settings.pause_on_focus_loss:
            self.pause()

    def _pause_if_away(self) -> None:
        # The focus left the app, not just for one of its own windows.
        if not self._closed and not self._has_focus():
            self.pause()

    def _has_focus(self) -> bool:
        try:
            return self.root.focus_get() is not None
        except KeyError:
            # A native dialog's widgets have no Tkinter object, but they
            # are the app's own.
            return True

    # Pause and autosave.

    def toggle_pause(self) -> None:
        """Pause the game, or resume it when paused."""
        if self.session.toggle_pause():
            self.autoplay = False
        self.draw(keep_highlight=True)

    def pause(self) -> None:
        """Pause the game in progress; nothing happens otherwise."""
        if self.session.pause():
            self.autoplay = False
            self.draw(keep_highlight=True)

    def offer_resume(self) -> None:
        """Offer the game an earlier run left unfinished, if there is one.

        Resuming loads it in the background; declining records it as
        abandoned.
        """
        offer = self.session.saved_game()
        if offer is None:
            return
        if self.ask_resume(RESUME_QUESTION.format(offer=offer.describe())):
            if self.session.resume_saved():
                self._watch()
        else:
            self.session.decline_saved()
            self.draw()

    def open_cell(self, cell: int, where: tuple[float, float] | None = None) -> None:
        """Reveal a cell, or chord it when it is an opened number.

        Ignored while background work is pending. A losing click that
        looks like a misclick is shown, then the player is asked whether
        it was one before the loss is recorded.

        Args:
            cell: Cell id.
            where: Where in the cell a mouse click landed (0 to 1 each
                way); None from the keyboard.
        """
        if self.session.asking:
            self.answer_why_not(cell)
            return
        self.session.confirm_risky = self.confirm_risky.get()
        if self.session.needs_confirmation(cell) and not self.ask_risky(RISKY_QUESTION):
            return
        if not self.session.open_cell(cell, where):
            return
        if self.session.busy:
            self._watch()
            return
        self.draw()
        misclick = self.session.misclick
        if misclick is not None:
            self.session.answer_misclick(self.ask_misclick(misclick.question()))
            self.draw()

    def flag_cell(self, cell: int) -> None:
        """Toggle a flag, unless background work is pending.

        Args:
            cell: Cell id.
        """
        if self.session.flag_cell(cell):
            self.draw()

    def mark_cell(self, cell: int) -> None:
        """Cycle a cell through safe mark, note and hidden, unless busy.

        Args:
            cell: Cell id.
        """
        if self.session.mark_cell(cell):
            self.draw()

    def cycle_cell(self, cell: int) -> None:
        """Step a cell through hidden, flag and safe mark.

        Ignored while background work is pending.

        Args:
            cell: Cell id.
        """
        if self.session.cycle_cell(cell):
            self.draw()

    def on_motion(self, event: tk.Event[tk.Canvas]) -> None:
        """Remember the cell under the pointer and hide the keyboard cursor.

        Args:
            event: Mouse event.
        """
        if self.keyboard.point(self.cell_at(event)):
            self._draw_cursor()

    # Keyboard play.

    @property
    def cursor(self) -> int | None:
        """Return the keyboard cursor's cell.

        Returns:
            Cell id, or None while the cursor is hidden.
        """
        return self.keyboard.cell

    def move_cursor(self, dx: int, dy: int) -> None:
        """Move the keyboard cursor, showing it first if hidden.

        Args:
            dx: Columns to move (negative is left).
            dy: Rows to move (negative is up).
        """
        self.keyboard.move(self.game.grid, dx, dy)
        self._draw_cursor()

    def activate_cursor(self) -> None:
        """Open or chord the cell under the keyboard cursor."""
        if self.keyboard.cell is not None:
            self.open_cell(self.keyboard.cell)

    def flag_cursor(self) -> None:
        """Flag or unflag the cell under the keyboard cursor."""
        if self.keyboard.cell is not None:
            self.flag_cell(self.keyboard.cell)

    def mark_cursor(self) -> None:
        """Mark or unmark the cell under the keyboard cursor as safe."""
        if self.keyboard.cell is not None:
            self.mark_cell(self.keyboard.cell)

    def _hide_cursor(self) -> None:
        if self.keyboard.hide():
            self._draw_cursor()

    def _draw_cursor(self) -> None:
        if not self.session.paused:
            self.board_view.draw_cursor(self.keyboard.cell, self.game.grid)

    # Drawing.

    def _tick(self) -> None:
        # Store the skill analyses finished in the background.
        self.session.skills.poll()
        self._show_status()
        self.root.after(TICK_MS, self._tick)

    def _show_status(self) -> None:
        session = self.session
        lost = not session.busy and self.game.status is GameStatus.LOST
        playing = not session.busy and self.game.status is GameStatus.PLAYING
        pause = ("Resume" if session.paused else "Pause") if playing else None
        self.status_bar.show(session.status_text(), lost, session.can_undo, pause)
        # The ghost only reads the clock and the cell count: no assist.
        ghost = self.session.ghost() if self.show_ghost.get() else None
        self.ghost_strip.show(ghost)

    def draw(self, keep_highlight: bool = False) -> None:
        """Redraw the board and the status bar.

        Args:
            keep_highlight: Keep the current hint highlight; any other
                redraw follows a move and clears it.
        """
        if self.game is not self._shown:
            self._show_new_game()
        if not keep_highlight:
            self.highlight = None
        self.session.overlay = self.show_probability.get()
        self.session.confirm_risky = self.confirm_risky.get()
        self.session.flag_check = self.warn_flags.get()
        game = self.game
        self.paused.set(self.session.paused)
        self.no_chord.set(self.session.no_chord)
        self.hex_boards.set(self.session.hex)
        if self.session.paused:
            key = self.settings.bindings.label(Action.PAUSE)
            self.board_view.cover(game.grid, PAUSED_COVER.format(key=key))
            self._show_status()
            self._sync_menus()
            return
        odds = self.session.probabilities()
        numbers = (
            effective_numbers(game.grid, game.revealed, game.flags)
            if self.show_effective.get()
            else None
        )
        self.board_view.draw(
            game,
            odds,
            self.highlight,
            self.keyboard.cell,
            numbers=numbers,
            warnings=self.session.flag_warnings(),
            start=game.start_cell,
        )
        self.session.update()
        self._show_status()
        self._sync_menus()

    def shutdown(self) -> None:
        """Stop background work, close the worker pool and the window.

        The first call after a game was recorded shows the sitting's
        summary instead; closing it calls this again. Safe to call more
        than once.
        """
        if self._closed:
            return
        # The sitting's summary is shown once, before the first way out.
        if self.sitting_window is None and self.session.skills.sitting.records:
            self.sitting_window = SittingWindow(
                self.root, self.theme, self.session.skills.sitting, self.shutdown
            )
            return
        self._closed = True
        for window in self.puzzle_windows:
            window.runner.close()
        for estimates in self.probability_windows:
            estimates.runner.close()
        for editor in self.editors:
            if editor.window.winfo_exists():
                editor.editor.close()
        self.session.close()
        self.root.destroy()

    def _report_error(
        self,
        kind: type[BaseException],
        error: BaseException,
        tb: TracebackType | None,
    ) -> None:
        """Log an error raised in a Tk callback and tell the player once.

        Args:
            kind: The exception's class.
            error: The exception.
            tb: Its traceback.
        """
        written = record_crash(self.crash_log, kind, error, tb)
        if sys.stderr is not None:
            traceback.print_exception(kind, error, tb)
        if self._crash_shown:
            return
        self._crash_shown = True
        where = f"It was written to {self.crash_log}." if written else ""
        self.show_error(
            "Something went wrong",
            f"An error occurred: {error!r}. {where} The game keeps running, "
            "but if something looks wrong, save and restart.",
        )

    def run(self) -> None:
        """Enter the Tk main loop, shutting down cleanly however it ends."""
        try:
            self.root.mainloop()
        finally:
            if not self._closed:
                self._closed = True
                self.session.close()


def default_workers() -> int:
    """Pick the generator's worker count for this machine.

    Returns:
        Up to 4 workers, leaving one core for the UI; at least 1.
    """
    return max(1, min(4, (os.cpu_count() or 1) - 1))


def run() -> None:
    """Launch the application."""
    App().run()
