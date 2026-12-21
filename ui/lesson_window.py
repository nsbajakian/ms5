"""The lessons window: one lesson per rule, with its patterns.

The list on the left names the lessons with their progress. The right
side shows the chosen lesson's text and its patterns, one at a time, on
a small board; Show answer outlines what the pattern proves (safe cells
green, mines red) and explains it. Puzzles opens the lesson's puzzles in
the puzzle window, and the drill button starts the rule's drill in the
main window. What is shown is decided by ``game.lessons.LessonBook``;
progress is read again whenever the window gets the focus.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Iterable
from typing import Final

from analysis import Explanation
from game.lessons import LESSONS, Lesson, LessonBook
from game.practice_log import Attempt

from . import widgets
from .board_view import BoardView
from .puzzle_window import PuzzleBoard
from .theme import GAP, PAD, SECTION, Theme

LIST_WIDTH: Final = 22


class LessonWindow:
    """Show the lessons and their patterns, and start puzzles and drills."""

    def __init__(
        self,
        root: tk.Tk,
        theme: Theme,
        attempts: Callable[[], Iterable[Attempt]],
        puzzles: Callable[[Lesson], object],
        drill: Callable[[Lesson], object],
        cell_size: int,
    ) -> None:
        """Open the window at the first lesson not yet passed.

        Args:
            root: Main window.
            theme: Colors.
            attempts: Reads the practice log, for progress.
            puzzles: Opens a lesson's puzzles.
            drill: Starts a lesson's drill.
            cell_size: Cell edge in pixels.
        """
        self.theme = theme
        self.book = LessonBook(attempts)
        self._puzzles = puzzles
        self._drill = drill
        self.window = widgets.window(root, theme, "Lessons", transient=False)
        buttons = widgets.button_row(
            self.window,
            theme,
            [("Puzzles…", self.puzzles), ("", self.drill)],
            close=self.close,
        )
        self.puzzles_button, self.drill_button = buttons[:2]
        body = widgets.section(self.window, theme, first=True)
        self.lessons = widgets.list_box(
            body, theme, height=len(LESSONS), width=LIST_WIDTH, fixed=False
        )
        self.lessons.pack(side="left", fill="y", anchor="n")
        self.lessons.bind("<<ListboxSelect>>", self._selected)
        page = widgets.frame(body, theme)
        page.pack(side="left", fill="both", expand=True, padx=(SECTION, 0))
        self.title = tk.StringVar(master=self.window)
        self.text = tk.StringVar(master=self.window)
        self.heading = tk.StringVar(master=self.window)
        self.explanation = tk.StringVar(master=self.window)
        self.progress = tk.StringVar(master=self.window)
        widgets.heading(page, theme, textvariable=self.title).pack(
            fill="x", pady=(0, GAP)
        )
        widgets.body_text(page, theme, textvariable=self.text)
        widgets.heading(page, theme, textvariable=self.heading).pack(
            fill="x", pady=(SECTION - GAP, GAP)
        )
        self.board_view = BoardView(page, theme, cell_size)
        self.board_view.canvas.pack_configure(anchor="w", padx=0)
        widgets.body_text(page, theme, textvariable=self.explanation)
        patterns = widgets.frame(page, theme)
        patterns.pack(fill="x", pady=(GAP, PAD))
        self.previous_button = widgets.button(
            patterns, "Previous", lambda: self.step(-1)
        )
        self.previous_button.pack(side="left")
        self.next_button = widgets.button(patterns, "Next", lambda: self.step(1))
        self.next_button.pack(side="left", padx=(GAP, 0))
        self.answer_button = widgets.button(patterns, "", self.toggle_answer)
        self.answer_button.pack(side="left", padx=(GAP, 0))
        widgets.body_text(page, theme, textvariable=self.progress, secondary=True)
        self.window.bind("<FocusIn>", self._focused)
        self.draw()

    def _selected(self, _event: object) -> None:
        chosen = self.lessons.curselection()  # type: ignore[no-untyped-call]  # untyped in typeshed
        if chosen:
            self.choose(chosen[0])

    def _focused(self, _event: object) -> None:
        self.refresh()

    def choose(self, index: int) -> None:
        """Open a lesson.

        Args:
            index: The lesson's place in the list.
        """
        self.book.choose(index)
        self.draw()

    def step(self, delta: int) -> None:
        """Show the previous or next pattern.

        Args:
            delta: -1 or 1.
        """
        if self.book.step_pattern(delta):
            self.draw()

    def toggle_answer(self) -> None:
        """Show or hide what the pattern proves."""
        self.book.toggle_answer()
        self.draw()

    def refresh(self) -> None:
        """Read the progress again and redraw."""
        self.book.refresh()
        self.draw()

    def puzzles(self) -> object:
        """Open the lesson's puzzles.

        Returns:
            Whatever the opener returns (the puzzle window).
        """
        return self._puzzles(self.book.lesson)

    def drill(self) -> object:
        """Start the lesson's drill in the main window.

        Returns:
            Whatever the starter returns.
        """
        return self._drill(self.book.lesson)

    def draw(self) -> None:
        """Bring the list, text, pattern board and buttons up to date."""
        book = self.book
        lesson = book.lesson
        index = LESSONS.index(lesson)
        self.lessons.delete(0, "end")
        for item in LESSONS:
            self.lessons.insert("end", book.label(item))
        self.lessons.selection_set(index)
        self.title.set(lesson.title)
        self.text.set(lesson.text)
        self.heading.set(book.pattern_heading())
        self.explanation.set(book.pattern_text())
        self.progress.set(book.progress_text())
        count = len(lesson.patterns)
        self.previous_button.configure(
            state="normal" if book.pattern_index > 0 else "disabled"
        )
        self.next_button.configure(
            state="normal" if book.pattern_index < count - 1 else "disabled"
        )
        self.answer_button.configure(
            text="Hide answer" if book.answer_shown else "Show answer"
        )
        self.drill_button.configure(text=f"Play the {lesson.drill.label}")
        pattern = book.pattern
        position = pattern.position
        shown = PuzzleBoard(position.grid, position.board, position.revealed)
        self.board_view.resize(position.grid)
        highlight = None
        if book.answer_shown:
            highlight = Explanation(
                pattern.rule,
                pattern.text,
                frozenset(),
                frozenset(),
                pattern.safe,
                pattern.mines,
            )
        self.board_view.draw(shown, None, highlight)

    def close(self) -> None:
        """Close the window."""
        self.window.destroy()
