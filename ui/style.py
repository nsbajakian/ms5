"""The app's ttk theme and named fonts.

``install`` runs once per ``Tk`` root, before any window is built. It
creates the named fonts from ``theme.FONTS`` and a ttk theme, ``ms5``,
built on ``clam``: unlike the native themes, ``clam`` honors colors on
Windows, macOS and Linux, so buttons and other controls look the same
dark way everywhere. Plain ``tk`` widgets (canvas, text, list, frame,
label) are not affected; they take their colors from ``Theme``.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Final

from .theme import FONT_BODY, FONTS, GAP, PAD, Theme

THEME_NAME: Final = "ms5"
# A button for the action a window is mostly for, drawn with an accent
# border.
PRIMARY_BUTTON: Final = "Primary.TButton"
# A button with no vertical padding, for bars where height is tight
# (the main window's status bar).
COMPACT_BUTTON: Final = "Compact.TButton"
# The custom menu bar's buttons (on the bar) and its drop-down entries:
# flat, borderless and only as wide as their text.
MENU_BAR_BUTTON: Final = "MenuBar.TButton"
MENU_ITEM_BUTTON: Final = "MenuItem.TButton"


def install(root: tk.Misc, theme: Theme) -> ttk.Style:
    """Create the named fonts and the ttk theme, and switch to it.

    Calling it again on the same root changes nothing that matters: the
    fonts and the theme's settings are simply applied once more.

    Args:
        root: The ``Tk`` root (or any widget of it).
        theme: Colors.

    Returns:
        The root's ``ttk.Style``.
    """
    install_fonts(root)
    style = ttk.Style(root)
    if THEME_NAME not in style.theme_names():
        style.theme_create(THEME_NAME, parent="clam")
    style.theme_use(THEME_NAME)
    _configure(style, theme)
    # A combo box's drop-down list is a plain Tk list box.
    root.option_add("*TCombobox*Listbox.background", theme.panel)
    root.option_add("*TCombobox*Listbox.foreground", theme.text)
    root.option_add("*TCombobox*Listbox.selectBackground", theme.hover)
    root.option_add("*TCombobox*Listbox.selectForeground", theme.strong)
    root.option_add("*TCombobox*Listbox.font", FONT_BODY)
    return style


def install_fonts(root: tk.Misc) -> None:
    """Create or update the named fonts in ``theme.FONTS``.

    Args:
        root: Any widget of the ``Tk`` root the fonts belong to.
    """
    existing = set(tkfont.names(root))
    for name, (base, size, weight) in FONTS.items():
        family = tkfont.nametofont(base, root).actual("family")
        options = ("-family", family, "-size", size, "-weight", weight)
        # Through Tcl, not ``tkfont.Font``: a ``Font`` object deletes its
        # named font when it is garbage collected.
        action = "configure" if name in existing else "create"
        root.tk.call("font", action, name, *options)


def _configure(style: ttk.Style, theme: Theme) -> None:
    style.configure(
        ".",
        background=theme.background,
        foreground=theme.text,
        font=FONT_BODY,
        bordercolor=theme.outline,
        darkcolor=theme.raised,
        lightcolor=theme.raised,
        troughcolor=theme.panel,
        fieldbackground=theme.panel,
        selectbackground=theme.hover,
        selectforeground=theme.strong,
        insertcolor=theme.strong,
        focuscolor=theme.accent,
        arrowcolor=theme.text,
        relief="flat",
    )
    style.map(
        ".",
        foreground=[("disabled", theme.disabled)],
        background=[("disabled", theme.background)],
    )
    style.configure("TFrame", background=theme.background)
    style.configure("TLabel", background=theme.background, foreground=theme.text)
    style.configure(
        "TButton",
        background=theme.raised,
        foreground=theme.text,
        bordercolor=theme.outline,
        lightcolor=theme.raised,
        darkcolor=theme.raised,
        padding=(PAD + GAP, GAP),
        anchor="center",
        # clam draws the border (in ``bordercolor``) only when raised;
        # matching light and dark colors keep it from looking 3D.
        relief="raised",
    )
    style.map(
        "TButton",
        background=[
            ("disabled", theme.background),
            ("pressed", theme.pressed),
            ("active", theme.hover),
        ],
        lightcolor=[("pressed", theme.pressed), ("active", theme.hover)],
        darkcolor=[("pressed", theme.pressed), ("active", theme.hover)],
        foreground=[("disabled", theme.disabled), ("active", theme.strong)],
        bordercolor=[("focus", theme.accent)],
    )
    style.configure(PRIMARY_BUTTON, bordercolor=theme.accent)
    style.map(PRIMARY_BUTTON, bordercolor=[("disabled", theme.outline)])
    style.configure(COMPACT_BUTTON, padding=(PAD, 0))
    _configure_menu_buttons(style, theme)
    for check in ("TCheckbutton", "TRadiobutton"):
        style.configure(
            check,
            background=theme.background,
            foreground=theme.text,
            indicatorbackground=theme.panel,
            indicatorforeground=theme.strong,
            indicatormargin=(0, 0, GAP + 2, 0),
            upperbordercolor=theme.outline,
            lowerbordercolor=theme.outline,
            padding=(0, 1),
        )
        style.map(
            check,
            background=[("active", theme.background)],
            foreground=[("disabled", theme.disabled), ("active", theme.strong)],
            indicatorbackground=[
                ("disabled", theme.background),
                ("selected", theme.accent),
                ("active", theme.hover),
            ],
        )
    for field in ("TEntry", "TSpinbox", "TCombobox"):
        style.configure(
            field,
            fieldbackground=theme.panel,
            foreground=theme.strong,
            background=theme.raised,
            bordercolor=theme.outline,
            lightcolor=theme.panel,
            darkcolor=theme.panel,
            arrowcolor=theme.text,
            padding=(GAP, 2),
        )
        style.map(
            field,
            bordercolor=[("focus", theme.accent)],
            lightcolor=[("focus", theme.panel)],
            fieldbackground=[("disabled", theme.background)],
            foreground=[("disabled", theme.disabled)],
            background=[("active", theme.hover), ("pressed", theme.pressed)],
        )
    # Picking an entry leaves no text selection in a read-only box.
    style.map(
        "TCombobox",
        selectbackground=[("readonly", theme.panel)],
        selectforeground=[("readonly", theme.strong)],
    )
    for orient in ("Horizontal", "Vertical"):
        style.configure(
            f"{orient}.TScrollbar",
            background=theme.raised,
            troughcolor=theme.background,
            bordercolor=theme.background,
            lightcolor=theme.raised,
            darkcolor=theme.raised,
            arrowcolor=theme.secondary,
            gripcount=0,
        )
        style.map(
            f"{orient}.TScrollbar",
            background=[("pressed", theme.pressed), ("active", theme.hover)],
        )
        style.configure(
            f"{orient}.TScale",
            background=theme.raised,
            troughcolor=theme.panel,
            bordercolor=theme.outline,
            lightcolor=theme.raised,
            darkcolor=theme.raised,
        )
        style.map(
            f"{orient}.TScale",
            background=[("pressed", theme.pressed), ("active", theme.hover)],
        )
        style.configure(
            f"{orient}.TProgressbar",
            background=theme.accent,
            troughcolor=theme.panel,
            bordercolor=theme.outline,
            lightcolor=theme.accent,
            darkcolor=theme.accent,
        )
    style.configure("TSeparator", background=theme.outline)


def _configure_menu_buttons(style: ttk.Style, theme: Theme) -> None:
    # The custom menu bar sits on the panel color; its buttons blend into
    # it until hovered, as a native menu bar's entries do.
    for name, padding, anchor in (
        (MENU_BAR_BUTTON, (PAD + 2, 2), "center"),
        (MENU_ITEM_BUTTON, (PAD + 2, 0), "w"),
    ):
        style.configure(
            name,
            background=theme.panel,
            foreground=theme.text,
            bordercolor=theme.panel,
            lightcolor=theme.panel,
            darkcolor=theme.panel,
            focuscolor=theme.panel,
            padding=padding,
            anchor=anchor,
            width=0,
            relief="flat",
        )
        style.map(
            name,
            background=[
                ("disabled", theme.panel),
                ("pressed", theme.pressed),
                ("active", theme.hover),
            ],
            lightcolor=[("pressed", theme.pressed), ("active", theme.hover)],
            darkcolor=[("pressed", theme.pressed), ("active", theme.hover)],
            bordercolor=[("pressed", theme.pressed), ("active", theme.hover)],
            foreground=[("disabled", theme.disabled), ("active", theme.strong)],
        )
