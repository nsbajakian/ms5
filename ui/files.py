"""Save and open games through file dialogs."""

from __future__ import annotations

import time
import tkinter as tk
from collections.abc import Callable
from concurrent.futures import Future
from functools import partial
from pathlib import Path
from tkinter import filedialog
from typing import Any

from game import Game, SaveError, dumps, loads
from generator import Generator

SAVE_SUFFIX = ".ms5.json"
# Saves from before the rename to Minesweeper 5 use the old suffix; the
# format is the same, so Open lists both.
OLD_SAVE_SUFFIX = ".ms4.json"
FILE_TYPES = [("Minesweeper save", f"*{SAVE_SUFFIX}")]
OPEN_TYPES: list[tuple[str, str | tuple[str, ...]]] = [
    ("Minesweeper save", (f"*{SAVE_SUFFIX}", f"*{OLD_SAVE_SUFFIX}")),
    ("All files", "*"),
]

Submit = Callable[[Callable[[], Any], str, Callable[[Future[Any]], None]], None]


class FileActions:
    """Save the current game and load saved games.

    Loading regenerates and verifies the board, so it runs as background
    work through ``submit``; the current game stays until it succeeds.
    """

    def __init__(
        self,
        root: tk.Tk,
        generator: Generator,
        game: Callable[[], Game],
        busy: Callable[[], bool],
        submit: Submit,
        say: Callable[[str], None],
        install: Callable[[Game], None],
    ) -> None:
        """Wire the actions to the application.

        Args:
            root: Main window, parent of the dialogs.
            generator: Generator used to regenerate loaded boards.
            game: Returns the current game.
            busy: True while background work is pending.
            submit: Runs work in the background: ``(work, message, done)``.
            say: Shows a message in the explanation panel.
            install: Makes a loaded game current.
        """
        self._root = root
        self._generator = generator
        self._game = game
        self._busy = busy
        self._submit = submit
        self._say = say
        self._install = install

    def save_dialog(self) -> None:
        """Ask for a file name and save the game there."""
        if self._busy():
            return
        if self._game().generated is None:
            self.save_to(None)
            return
        path = filedialog.asksaveasfilename(
            parent=self._root,
            title="Save game",
            defaultextension=SAVE_SUFFIX,
            filetypes=FILE_TYPES,
        )
        if path:
            self.save_to(Path(path))

    def save_to(self, path: Path | None) -> bool:
        """Save the game, reporting problems in the explanation panel.

        Args:
            path: Destination file; None only checks that saving is
                possible.

        Returns:
            True when the game was written.
        """
        try:
            text = dumps(self._game(), time.monotonic())
        except SaveError as error:
            self._say(str(error))
            return False
        if path is None:
            return False
        try:
            path.write_text(text, encoding="utf-8")
        except OSError as error:
            self._say(f"Could not save: {error}")
            return False
        self._say(f"Saved to {path.name}.")
        return True

    def open_dialog(self) -> None:
        """Ask for a save file and load it."""
        if self._busy():
            return
        path = filedialog.askopenfilename(
            parent=self._root,
            title="Open game",
            filetypes=OPEN_TYPES,
        )
        if path:
            self.load_from(Path(path))

    def load_from(self, path: Path) -> None:
        """Load a saved game in the background.

        Args:
            path: Save file.
        """
        if self._busy():
            return
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            self._say(f"Could not open: {error}")
            return
        started = time.monotonic()
        self._submit(
            partial(loads, text, started, self._generator),
            "Loading…",
            partial(self._loaded, started),
        )

    def _loaded(self, started: float, future: Future[Any]) -> None:
        try:
            game = future.result()
        except SaveError as error:
            self._say(str(error))
            return
        assert isinstance(game, Game) and game.generated is not None
        # Regenerating the board took time; it does not count as play.
        game.resume_clock(started, time.monotonic())
        self._install(game)
        self._say("Game loaded.")
