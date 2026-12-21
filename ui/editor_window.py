"""The board editor's window: it draws ``game.editor`` and passes clicks on.

A left click places or removes a mine (drawn as a red dot), a right click
(or Ctrl-click) chooses the first click. The board is checked as it changes; what the
canvas shows and the text under it come from ``BoardEditor``. The proof
window lists the solver's steps, and choosing a step outlines it here.
"""

from __future__ import annotations

import sys
import tkinter as tk
from collections.abc import Callable, Mapping
from tkinter import messagebox
from typing import Final

from analysis import Explanation
from board import Board, Grid
from game.custom import MAX_SIDE, MIN_SIDE, VerifiedBoard
from game.editor import BoardEditor, EditorPicture

from . import widgets
from .board_view import BoardView
from .proof_window import open_proof_window
from .theme import GAP, HIGHLIGHT_PREMISE, HIGHLIGHT_SAFE, PAD, Theme

POLL_MS: Final = 100
OVERLAY_TAG: Final = "editor"
HELP: Final = (
    "Left click: place or remove a mine. Right click or Ctrl-click: choose "
    "the first click (outlined green). The board is checked as you edit."
)
REPLACE_QUESTION: Final = "A different board is saved as {name}. Replace it?"
NO_BOARDS: Final = "No saved boards"
# Width in pixels at which the help and the check's text wrap.
WRAP: Final = 520


def _ask_replace(question: str) -> bool:
    return bool(messagebox.askyesno("Replace board", question))


class _Shown:
    """The picture on the canvas: one object, so only changed cells redraw."""

    def __init__(self, picture: EditorPicture) -> None:
        self.picture = picture

    @property
    def grid(self) -> Grid:
        return self.picture.grid

    @property
    def board(self) -> Board:
        return self.picture.board

    @property
    def revealed(self) -> Mapping[int, int]:
        return self.picture.revealed

    @property
    def flags(self) -> frozenset[int]:
        return self.picture.flags

    @property
    def marks(self) -> frozenset[int]:
        return self.picture.marks

    @property
    def notes(self) -> frozenset[int]:
        return self.picture.notes

    @property
    def exploded(self) -> int | None:
        return self.picture.exploded

    @property
    def finished(self) -> bool:
        return self.picture.finished


class EditorWindow:
    """Edit, check, save and play custom boards."""

    def __init__(
        self,
        root: tk.Tk,
        theme: Theme,
        editor: BoardEditor,
        cell_size: int,
        play: Callable[[VerifiedBoard], object],
        confirm: Callable[[str], bool] = _ask_replace,
    ) -> None:
        """Open the window.

        Args:
            root: Main window.
            theme: Colors.
            editor: The editor's state; closed with the window.
            cell_size: Cell edge in pixels.
            play: Starts a custom game of a no-guess board.
            confirm: Asks before a save replaces a different board of the
                same name; a dialog by default.
        """
        self.theme = theme
        self.root = root
        self.editor = editor
        self._play = play
        self._confirm = confirm
        self.highlight: Explanation | None = None
        self.window = widgets.window(
            root, theme, "Board editor", on_close=self.close, transient=False
        )
        self.width = tk.StringVar(master=self.window, value=str(editor.width))
        self.height = tk.StringVar(master=self.window, value=str(editor.height))
        self.name = tk.StringVar(master=self.window, value=editor.name)
        self._build_controls()
        self.play_button, self.proof_button, _close = widgets.button_row(
            self.window,
            theme,
            (("Play", self.play), ("Proof…", self.show_proof)),
            close=self.close,
            primary=True,
        )
        body = widgets.section(self.window, theme)
        body.pack_configure(pady=(PAD, 0))
        self.board_view = BoardView(body, theme, cell_size)
        self.board_view.canvas.pack_configure(anchor="w", padx=0, pady=(0, PAD))
        canvas = self.board_view.canvas
        right = "2" if sys.platform == "darwin" else "3"
        canvas.bind("<Button-1>", self._left)
        canvas.bind("<Control-Button-1>", self._right)
        canvas.bind(f"<Button-{right}>", self._right)
        self.text = tk.StringVar(master=self.window)
        widgets.body_text(body, theme, textvariable=self.text, wrap=WRAP)
        self._shown: _Shown | None = None
        self.draw()
        self._after = self.window.after(POLL_MS, self._poll)

    def _build_controls(self) -> None:
        theme = self.theme
        size = widgets.section(self.window, theme, "Size", first=True)
        row = widgets.frame(size, theme)
        row.pack(fill="x")
        for label, variable in (("Width", self.width), ("Height", self.height)):
            widgets.label(row, theme, label).pack(side="left", padx=(0, GAP))
            widgets.spin_box(row, variable, MIN_SIDE, MAX_SIDE).pack(
                side="left", padx=(0, PAD)
            )
        widgets.button(row, "Resize", self.resize).pack(side="left", padx=(0, GAP))
        widgets.button(row, "Clear", self.clear).pack(side="left")
        library = widgets.section(self.window, theme, "Saved boards")
        row = widgets.frame(library, theme)
        row.pack(fill="x")
        widgets.label(row, theme, "Name").pack(side="left", padx=(0, GAP))
        widgets.entry(row, self.name, width=18).pack(side="left", padx=(0, GAP))
        widgets.button(row, "Save", self.save).pack(side="left")
        row = widgets.frame(library, theme)
        row.pack(fill="x", pady=(GAP, 0))
        self.saved = widgets.Choice(row, [(NO_BOARDS, "")], "", width=24)
        self.saved.widget.pack(side="left", padx=(0, GAP))
        self.open_button = widgets.button(row, "Open", self.open_saved)
        self.open_button.pack(side="left", padx=(0, GAP))
        self.delete_button = widgets.button(row, "Delete", self.delete)
        self.delete_button.pack(side="left")
        self._fill_saved()
        widgets.body_text(
            widgets.section(self.window, theme), theme, HELP, secondary=True, wrap=WRAP
        )

    def _fill_saved(self, choose: str | None = None) -> None:
        names = self.editor.library.names
        current = self.saved.get() if choose is None else choose
        if names:
            self.saved.set_options(
                [(name, name) for name in names],
                current if current in names else names[0],
            )
        else:
            self.saved.set_options([(NO_BOARDS, "")], "")
        self.saved.enable(bool(names))
        for button in (self.open_button, self.delete_button):
            button.state(["!disabled"] if names else ["disabled"])

    def _cell(self, event: tk.Event[tk.Canvas]) -> int | None:
        return self.board_view.cell_at(event.x, event.y, self.editor.grid)

    def _left(self, event: tk.Event[tk.Canvas]) -> None:
        cell = self._cell(event)
        if cell is not None:
            self.toggle_mine(cell)

    def _right(self, event: tk.Event[tk.Canvas]) -> str:
        cell = self._cell(event)
        if cell is not None:
            self.set_first_click(cell)
        # Ctrl-click must not also run the plain click's binding.
        return "break"

    def toggle_mine(self, cell: int) -> None:
        """Place a mine on a cell, or take it away.

        Args:
            cell: The cell.
        """
        self.editor.toggle_mine(cell)
        self.draw()

    def set_first_click(self, cell: int) -> None:
        """Choose the first click.

        Args:
            cell: The cell.
        """
        self.editor.set_first_click(cell)
        self.draw()

    def resize(self) -> None:
        """Apply the width and height fields."""
        try:
            width, height = int(self.width.get()), int(self.height.get())
        except ValueError:
            width = height = 0
        self.editor.resize(width, height)
        self.draw()

    def clear(self) -> None:
        """Remove every mine and the first click."""
        self.editor.clear()
        self.draw()

    def save(self) -> bool:
        """Save the board under the name field's name.

        Returns:
            True when it was saved.
        """
        name = self.name.get()
        if self.editor.replaces(name) and not self._confirm(
            REPLACE_QUESTION.format(name=name.strip())
        ):
            return False
        saved = self.editor.save(name) is not None
        if saved:
            self.name.set(self.editor.name)
            self._fill_saved(self.editor.name)
        self.draw()
        return saved

    def open_saved(self) -> None:
        """Edit the board chosen in the saved boards' menu."""
        if self.editor.open(self.saved.get()):
            self.width.set(str(self.editor.width))
            self.height.set(str(self.editor.height))
            self.name.set(self.editor.name)
        self.draw()

    def delete(self) -> None:
        """Delete the board chosen in the saved boards' menu."""
        self.editor.delete(self.saved.get())
        self._fill_saved()
        self.draw()

    def play(self) -> VerifiedBoard | None:
        """Save the board and play it as a custom game, if it is no-guess.

        Returns:
            The board played, or None when it cannot be.
        """
        name = self.name.get()
        if self.editor.replaces(name) and not self._confirm(
            REPLACE_QUESTION.format(name=name.strip())
        ):
            return None
        verified = self.editor.playable(name)
        if verified is not None:
            self.name.set(self.editor.name)
            self._fill_saved(self.editor.name)
            self._play(verified)
        self.draw()
        return verified

    def show_proof(self) -> tk.Toplevel | None:
        """List the steps the solver found; choosing one outlines it.

        Returns:
            The proof window, or None before a check has finished.
        """
        verdict = self.editor.verdict
        if verdict is None:
            return None
        return open_proof_window(
            self.root, self.theme, verdict.board.grid, verdict.proof, self.show
        )

    def show(self, item: Explanation) -> None:
        """Outline a proof step on the board.

        Args:
            item: The step's explanation.
        """
        self.highlight = item
        self.draw(keep_highlight=True)

    def _poll(self) -> None:
        if self.editor.poll():
            self.draw()
        self._after = self.window.after(POLL_MS, self._poll)

    def draw(self, keep_highlight: bool = False) -> None:
        """Bring the board, the outlines, the buttons and the text up to date.

        Args:
            keep_highlight: Keep the proof step outlined; any other redraw
                follows an edit and clears it.
        """
        editor = self.editor
        if not keep_highlight:
            self.highlight = None
        self.text.set(editor.text())
        verdict = editor.verdict
        self.proof_button.state(["disabled" if verdict is None else "!disabled"])
        playable = verdict is not None and verdict.no_guess
        self.play_button.state(["!disabled" if playable else "disabled"])
        picture = editor.picture()
        if self._shown is None or self._shown.grid != picture.grid:
            self.board_view.resize(picture.grid)
            self._shown = _Shown(picture)
        self._shown.picture = picture
        fills = dict.fromkeys(picture.shaded, self.theme.hidden)
        self.board_view.draw(self._shown, None, self.highlight, fills=fills)
        canvas = self.board_view.canvas
        canvas.delete(OVERLAY_TAG)
        for cell in picture.board.mines:
            self._dot(cell, picture.grid)
        for cell in picture.stuck:
            self._outline(cell, picture.grid, HIGHLIGHT_PREMISE[0])
        if picture.start is not None:
            self._outline(picture.start, picture.grid, HIGHLIGHT_SAFE[0])

    def _dot(self, cell: int, grid: Grid) -> None:
        # A mine, drawn as a dot so it reads the same with any font.
        size = self.board_view.cell_size
        x, y = grid.coords(cell)
        r = max(3, size // 4)
        cx, cy = x * size + size // 2, y * size + size // 2
        self.board_view.canvas.create_oval(
            cx - r,
            cy - r,
            cx + r,
            cy + r,
            fill=self.theme.mine,
            outline="",
            tags=OVERLAY_TAG,
        )

    def _outline(self, cell: int, grid: Grid, color: str) -> None:
        size = self.board_view.cell_size
        x, y = grid.coords(cell)
        self.board_view.canvas.create_rectangle(
            x * size + 2,
            y * size + 2,
            (x + 1) * size - 2,
            (y + 1) * size - 2,
            outline=color,
            width=3,
            tags=OVERLAY_TAG,
        )

    def close(self) -> None:
        """Stop checking and close the window."""
        self.window.after_cancel(self._after)
        self.editor.close()
        self.window.destroy()
