"""File dialogs for saving and opening games."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog

SAVE_SUFFIX = ".ms5.json"
FILE_TYPES = [("Minesweeper save", f"*{SAVE_SUFFIX}")]
OPEN_TYPES: list[tuple[str, str | tuple[str, ...]]] = [
    ("Minesweeper save", f"*{SAVE_SUFFIX}"),
    ("All files", "*"),
]


def ask_save_path(root: tk.Tk) -> Path | None:
    """Ask where to save the game.

    Args:
        root: Main window, parent of the dialog.

    Returns:
        The chosen file, or None when the dialog was canceled.
    """
    path = filedialog.asksaveasfilename(
        parent=root,
        title="Save game",
        defaultextension=SAVE_SUFFIX,
        filetypes=FILE_TYPES,
    )
    return Path(path) if path else None


def ask_open_path(root: tk.Tk) -> Path | None:
    """Ask which save file to open.

    Args:
        root: Main window, parent of the dialog.

    Returns:
        The chosen file, or None when the dialog was canceled.
    """
    path = filedialog.askopenfilename(
        parent=root, title="Open game", filetypes=OPEN_TYPES
    )
    return Path(path) if path else None


def ask_export_path(root: tk.Tk) -> Path | None:
    """Ask where to write the history as a CSV file.

    Args:
        root: Main window, parent of the dialog.

    Returns:
        The chosen file, or None when the dialog was canceled.
    """
    path = filedialog.asksaveasfilename(
        parent=root,
        title="Export history",
        defaultextension=".csv",
        initialfile="ms5-history.csv",
        filetypes=[("CSV file", "*.csv")],
    )
    return Path(path) if path else None
