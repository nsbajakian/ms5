"""Display scaling: DPI awareness, cell size, zoom and fitting the screen.

Cell sizes are in Tk pixels. On Windows and Linux one pixel is a device
pixel, so the base cell grows with the screen's DPI (96 DPI is 100%).
On macOS Tk works in points and draws Retina detail itself, so the
reported 72 DPI never shrinks the base size.
"""

from __future__ import annotations

import sys
import tkinter as tk

BASE_CELL = 28
BASE_DPI = 96.0
ZOOM_LEVELS = (0.6, 0.75, 0.9, 1.0, 1.15, 1.3, 1.5, 1.75, 2.0)
DEFAULT_ZOOM = ZOOM_LEVELS.index(1.0)
MIN_CELL = 12
# Room for the window frame, the top bar and the explanation panel.
CHROME_WIDTH = 40
CHROME_HEIGHT = 220


def nearest_zoom(factor: float) -> int:
    """Find the zoom level closest to a saved zoom factor.

    Args:
        factor: A zoom factor, such as 1.0 or 1.3.

    Returns:
        Index into ``ZOOM_LEVELS``.
    """
    return min(range(len(ZOOM_LEVELS)), key=lambda i: abs(ZOOM_LEVELS[i] - factor))


def enable_dpi_awareness() -> None:
    """Ask Windows for per-monitor DPI awareness, before Tk starts.

    Without it, Windows draws the app at 96 DPI and stretches the
    bitmap, which looks blurry at 125-200%. Elsewhere this does nothing.
    """
    if sys.platform != "win32":
        return
    import ctypes

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor
    except AttributeError, OSError:
        try:
            ctypes.windll.user32.SetProcessDPIAware()  # Vista-era fallback
        except AttributeError, OSError:
            pass


def dpi_factor(root: tk.Misc) -> float:
    """Return the screen's scaling relative to 96 DPI, never below 1.

    Args:
        root: Any widget; Tk's ``tk scaling`` decides the result.

    Returns:
        1.0 at 100%, 1.5 at 150%, and so on.
    """
    return max(1.0, root.winfo_fpixels("1i") / BASE_DPI)


def cell_size(factor: float, zoom_index: int) -> int:
    """Return the cell edge for a DPI factor and zoom level.

    Args:
        factor: Result of ``dpi_factor``.
        zoom_index: Index into ``ZOOM_LEVELS``; clamped.

    Returns:
        Cell edge in pixels.
    """
    zoom = ZOOM_LEVELS[max(0, min(zoom_index, len(ZOOM_LEVELS) - 1))]
    return max(MIN_CELL, round(BASE_CELL * factor * zoom))


def fit_cell(size: int, columns: int, rows: int, screen: tuple[int, int]) -> int:
    """Shrink a cell size, if needed, so the window fits on the screen.

    Args:
        size: Desired cell edge.
        columns: Board width in cells.
        rows: Board height in cells.
        screen: Screen ``(width, height)`` in pixels.

    Returns:
        The desired size, or the largest that fits (at least ``MIN_CELL``).
    """
    width, height = screen
    largest = min((width - CHROME_WIDTH) // columns, (height - CHROME_HEIGHT) // rows)
    return max(MIN_CELL, min(size, largest))


def number_font(size: int) -> tuple[str, int, str]:
    """Return the clue-number font for a cell size.

    Negative sizes are pixels, so text tracks the cell exactly.

    Args:
        size: Cell edge in pixels.

    Returns:
        Tk font description.
    """
    return ("TkDefaultFont", -max(8, round(size * 0.48)), "bold")


def small_font(size: int) -> tuple[str, int]:
    """Return the probability-overlay font for a cell size.

    Args:
        size: Cell edge in pixels.

    Returns:
        Tk font description.
    """
    return ("TkDefaultFont", -max(7, round(size * 0.33)))


def symbol_font(size: int) -> tuple[str, int]:
    """Return the flag and mine symbol font for a cell size.

    Args:
        size: Cell edge in pixels.

    Returns:
        Tk font description.
    """
    return ("TkDefaultFont", -max(8, round(size * 0.48)))
