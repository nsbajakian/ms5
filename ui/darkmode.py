"""Dark window title bars on Windows.

Windows 10 (build 18985 and later) and Windows 11 draw a window's title
bar dark when asked through the DWM attribute
``DWMWA_USE_IMMERSIVE_DARK_MODE``. Tk has no option for it, so this
calls the API directly. Elsewhere it does nothing: macOS follows the
system appearance, and on Linux the window manager decides.
"""

from __future__ import annotations

import sys
import tkinter as tk

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
# SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_FRAMECHANGED: redraw the
# frame without moving, resizing or restacking the window.
FRAME_CHANGED = 0x0001 | 0x0002 | 0x0004 | 0x0020


def enable_dark_title_bar(window: tk.Misc) -> bool:
    """Ask Windows to draw a window's title bar in dark colors.

    Args:
        window: A ``Tk`` or ``Toplevel`` window.

    Returns:
        True if Windows accepted the request; False on other platforms,
        on Windows versions without the attribute, or on failure.
    """
    if sys.platform != "win32":
        return False
    import ctypes

    try:
        # The window must exist before it has a native handle.
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        value = ctypes.c_int(1)
        result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd,
            DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(value),
            ctypes.sizeof(value),
        )
        ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, FRAME_CHANGED)
    except AttributeError, OSError:
        return False
    return result == 0
