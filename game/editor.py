"""The board editor's decisions, kept apart from its window.

The editor holds a size, the mines and the first click. Every change
checks the board again on a background thread (``game.custom.check``);
``poll`` takes the verdict once it is ready, and a verdict for a layout
that has changed since is dropped. Boards are saved in the library by
name, and a no-guess board can be played as a custom game.
"""

from __future__ import annotations

from collections.abc import Mapping
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import Final

from board import Board, Grid

from .custom import (
    MAX_SIDE,
    MIN_SIDE,
    BoardLibrary,
    CustomBoard,
    Verdict,
    VerifiedBoard,
    check,
)

__all__ = [
    "CHECKING",
    "CHOOSE_FIRST",
    "FIRST_NOT_MINE",
    "MINE_NOT_FIRST",
    "NEEDS_GUESS",
    "BoardEditor",
    "EditorPicture",
]

DEFAULT_SIDE: Final = 9
# The name a layout is checked under before it has one.
UNNAMED: Final = "Unnamed"
CHOOSE_FIRST: Final = "Right-click a cell to choose the first click."
CHECKING: Final = "Checking…"
MINE_NOT_FIRST: Final = "The first click cannot hold a mine."
FIRST_NOT_MINE: Final = "The first click cannot be a mine: remove the mine first."
NEEDS_GUESS: Final = "Only a no-guess board can be played."


@dataclass(frozen=True, slots=True)
class EditorPicture:
    """What the editor's canvas shows.

    Every safe cell is shown open with its number and every mine is
    shown, so the layout can be read at a glance. When the board needs a
    guess, ``shaded`` holds the safe cells the solver never opened and
    ``stuck`` the undecided cells beside the ones it did: where it stops.

    Attributes:
        grid: The geometry.
        board: The layout.
        revealed: Each safe cell's number.
        shaded: Safe cells the solver did not open.
        stuck: Undecided cells beside the opened ones.
        start: The first click, if chosen.
    """

    grid: Grid
    board: Board
    revealed: Mapping[int, int]
    shaded: frozenset[int] = frozenset()
    stuck: frozenset[int] = frozenset()
    start: int | None = None
    flags: frozenset[int] = frozenset()
    marks: frozenset[int] = frozenset()
    notes: frozenset[int] = frozenset()
    exploded: int | None = None
    finished: bool = True


class BoardEditor:
    """Edit a board, check it as it changes, save it and play it."""

    def __init__(
        self,
        library: BoardLibrary,
        *,
        executor: Executor | None = None,
        width: int = DEFAULT_SIDE,
        height: int = DEFAULT_SIDE,
    ) -> None:
        """Start with an empty board.

        Args:
            library: The saved boards.
            executor: Runs the checks; one thread if omitted.
            width: Columns to start with.
            height: Rows to start with.
        """
        self.library = library
        self._executor = executor or ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="editor"
        )
        self.width, self.height = width, height
        self.mines: set[int] = set()
        self.first_click: int | None = None
        self.name = ""
        # The last thing the editor told the player, until the next change.
        self.message = ""
        self.verdict: Verdict | None = None
        self._pending: Future[Verdict] | None = None

    @property
    def grid(self) -> Grid:
        """Return the board's geometry.

        Returns:
            Grid.
        """
        return Grid(self.width, self.height)

    @property
    def checking(self) -> bool:
        """Return whether a check is still running.

        Returns:
            True from a change until ``poll`` takes its verdict.
        """
        return self._pending is not None

    def layout(self) -> CustomBoard | None:
        """Return the board as it stands, under a placeholder name.

        Returns:
            The board, or None before the first click is chosen.
        """
        if self.first_click is None:
            return None
        return CustomBoard(
            UNNAMED,
            self.width,
            self.height,
            frozenset(self.mines),
            self.first_click,
        )

    def resize(self, width: int, height: int) -> bool:
        """Change the size, keeping the mines and first click that still fit.

        Args:
            width: New columns.
            height: New rows.

        Returns:
            False when a side is out of range (the player is told).
        """
        if not (MIN_SIDE <= width <= MAX_SIDE and MIN_SIDE <= height <= MAX_SIDE):
            self.message = f"A side has {MIN_SIDE} to {MAX_SIDE} cells."
            return False
        old = self.grid
        new = Grid(width, height)

        def moved(cell: int) -> int | None:
            x, y = old.coords(cell)
            return new.cell(x, y) if new.contains(x, y) else None

        self.mines = {c for c in map(moved, self.mines) if c is not None}
        self.first_click = None if self.first_click is None else moved(self.first_click)
        self.width, self.height = width, height
        self._changed()
        return True

    def toggle_mine(self, cell: int) -> bool:
        """Place a mine on a cell, or take it away.

        Args:
            cell: The cell.

        Returns:
            False when the cell is the first click (the player is told).
        """
        if cell == self.first_click:
            self.message = MINE_NOT_FIRST
            return False
        self.mines ^= {cell}
        self._changed()
        return True

    def set_first_click(self, cell: int) -> bool:
        """Choose the cell the game starts from.

        Args:
            cell: The cell.

        Returns:
            False when it holds a mine (the player is told).
        """
        if cell in self.mines:
            self.message = FIRST_NOT_MINE
            return False
        self.first_click = cell
        self._changed()
        return True

    def clear(self) -> None:
        """Remove every mine and the first click."""
        self.mines = set()
        self.first_click = None
        self._changed()

    def open(self, name: str) -> bool:
        """Edit a saved board.

        Args:
            name: Its name.

        Returns:
            False when there is no board by that name.
        """
        board = self.library.get(name)
        if board is None:
            self.message = f"There is no saved board named {name}."
            return False
        self.width, self.height = board.width, board.height
        self.mines = set(board.mines)
        self.first_click = board.first_click
        self.name = name
        self._changed()
        self.message = f"Opened {name}."
        return True

    def replaces(self, name: str) -> bool:
        """Return whether saving under a name would change a saved board.

        Args:
            name: The name to save under.

        Returns:
            True when a different layout is saved under that name.
        """
        saved = self.library.get(name.strip())
        board = self.layout()
        return (
            saved is not None
            and board is not None
            and saved != board.renamed(saved.name)
        )

    def save(self, name: str) -> CustomBoard | None:
        """Save the board in the library under a name.

        Args:
            name: The name; spaces around it are dropped.

        Returns:
            The saved board, or None when it could not be saved (the
            player is told why).
        """
        board = self.layout()
        if board is None:
            self.message = CHOOSE_FIRST
            return None
        try:
            named = board.renamed(name.strip())
            self.library.put(named)
        except ValueError as error:
            self.message = str(error)
            return None
        except OSError as error:
            self.message = f"Could not save the board: {error}"
            return None
        self.name = named.name
        self.message = f"Saved {named.name}."
        return named

    def delete(self, name: str) -> bool:
        """Delete a saved board.

        Args:
            name: Its name.

        Returns:
            True when it was deleted.
        """
        try:
            deleted = self.library.remove(name)
        except OSError as error:
            self.message = f"Could not delete the board: {error}"
            return False
        self.message = f"Deleted {name}." if deleted else f"There is no board {name}."
        return deleted

    def playable(self, name: str) -> VerifiedBoard | None:
        """Save the board and return it ready to play, if it is no-guess.

        Args:
            name: The name to save and record it under.

        Returns:
            The board with its proof; None while checking, when it needs a
            guess or when it cannot be saved (the player is told).
        """
        verdict = self.verdict
        if self.checking or verdict is None:
            self.message = CHECKING if self.checking else CHOOSE_FIRST
            return None
        verified = verdict.verified
        if verified is None:
            self.message = NEEDS_GUESS
            return None
        board = self.save(name)
        if board is None:
            return None
        return VerifiedBoard(board, verified.generated)

    def poll(self) -> bool:
        """Take the verdict of the check, once it is ready.

        Returns:
            True when a verdict arrived on this call.
        """
        pending = self._pending
        if pending is None or not pending.done():
            return False
        self._pending = None
        self.verdict = pending.result()
        return True

    def picture(self) -> EditorPicture:
        """Work out what the canvas shows.

        Returns:
            The layout, with where the solver stops once a check has
            found that the board needs a guess.
        """
        board = Board(self.grid, frozenset(self.mines))
        revealed = {
            cell: board.clue(cell)
            for cell in board.grid.cells()
            if cell not in self.mines
        }
        verdict = self.verdict
        shaded = stuck = frozenset[int]()
        if verdict is not None and not verdict.no_guess:
            stuck = verdict.stuck
            shaded = frozenset(revealed) - verdict.opened
        return EditorPicture(
            board.grid, board, revealed, shaded, stuck, self.first_click
        )

    def text(self) -> str:
        """Describe the board and what the check found.

        Returns:
            The size and mines, then the verdict or what to do next.
        """
        count = len(self.mines)
        noun = "mine" if count == 1 else "mines"
        head = f"{self.width} by {self.height}, {count} {noun}."
        if self.first_click is None:
            tail = CHOOSE_FIRST
        elif self.checking or self.verdict is None:
            tail = CHECKING
        else:
            tail = self.verdict.describe()
        lines = [f"{head} {tail}"]
        if self.message:
            lines.append(self.message)
        return "\n".join(lines)

    def close(self) -> None:
        """Stop checking."""
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _changed(self) -> None:
        # A new layout: drop the old verdict and check the new one. A
        # check already running finishes, and its verdict is ignored.
        self.message = ""
        self.verdict = None
        if self._pending is not None:
            self._pending.cancel()
            self._pending = None
        board = self.layout()
        if board is not None:
            self._pending = self._executor.submit(check, board)
