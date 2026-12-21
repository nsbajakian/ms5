"""The menu bar: native Tk menus, or a dark custom bar on Windows.

The menus are described once as data (``Menu`` and ``MenuEntry``) and
built by one of two classes with the same small interface:

- ``NativeMenuBar`` uses ``tk.Menu``. It is the default on macOS, where
  it becomes the system menu bar and keeps the system's look, and on
  Linux, where it takes the theme's colors.
- ``DarkMenuBar`` draws its own bar and drop-downs from frames and ttk
  buttons (in the ``ui.style`` menu button styles), because Windows
  always draws ``tk.Menu`` bars in the light system colors, which clash
  with the dark theme.
"""

from __future__ import annotations

import sys
import tkinter as tk
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from tkinter import ttk
from typing import Literal, Protocol

from .style import MENU_BAR_BUTTON, MENU_ITEM_BUTTON
from .theme import FONT_BODY, GAP, PAD, Theme

__all__ = [
    "SEPARATOR",
    "DarkMenuBar",
    "Menu",
    "MenuBar",
    "MenuEntry",
    "NativeMenuBar",
    "build_menu_bar",
    "color_native_menu",
    "use_dark_menu",
]

CHECK_MARK = "✓"


@dataclass(frozen=True, slots=True)
class MenuEntry:
    """One item of a drop-down menu.

    Attributes:
        label: Text shown; also the entry's name for ``set_enabled``.
        command: Called when the entry is chosen; None for a separator.
        accelerator: Shortcut text shown beside the label.
        variable: Makes the entry a check item showing this variable.
        enabled: Whether the entry starts enabled.
    """

    label: str
    command: Callable[[], object] | None = None
    accelerator: str = ""
    variable: tk.BooleanVar | None = None
    enabled: bool = True

    @property
    def separator(self) -> bool:
        """Return whether this entry is a separator.

        Returns:
            True for a separator.
        """
        return self.command is None


SEPARATOR = MenuEntry("")


@dataclass(frozen=True, slots=True)
class Menu:
    """A drop-down menu on the bar.

    Attributes:
        label: Text on the bar.
        entries: Items, top to bottom.
    """

    label: str
    entries: Sequence[MenuEntry]


class MenuBar(Protocol):
    """Interface shared by both menu bars."""

    def set_enabled(self, menu: str, entry: str, enabled: bool) -> None:
        """Enable or disable one entry.

        Args:
            menu: Label of the menu holding the entry.
            entry: Label of the entry.
            enabled: New state.
        """

    def is_enabled(self, menu: str, entry: str) -> bool:
        """Return whether one entry is enabled.

        Args:
            menu: Label of the menu holding the entry.
            entry: Label of the entry.

        Returns:
            True when the entry can be chosen.
        """

    def set_accelerator(self, menu: str, entry: str, text: str) -> None:
        """Change the shortcut text shown beside an entry.

        Args:
            menu: Label of the menu holding the entry.
            entry: Label of the entry.
            text: New shortcut text; empty for none.
        """


class NativeMenuBar:
    """Menus built from ``tk.Menu`` and set as the window's menu bar."""

    def __init__(self, root: tk.Tk, theme: Theme, menus: Sequence[Menu]) -> None:
        """Build the menus and attach them to ``root``.

        Args:
            root: Main window.
            theme: Colors, used everywhere but on macOS.
            menus: Menus, left to right.
        """
        self.bar = tk.Menu(root)
        color_native_menu(self.bar, theme)
        self.menus: dict[str, tk.Menu] = {}
        for menu in menus:
            drop = tk.Menu(self.bar, tearoff=False)
            color_native_menu(drop, theme)
            for entry in menu.entries:
                _add_native_entry(drop, entry)
            self.bar.add_cascade(label=menu.label, menu=drop)
            self.menus[menu.label] = drop
        root.config(menu=self.bar)

    def set_enabled(self, menu: str, entry: str, enabled: bool) -> None:
        """Enable or disable one entry.

        Args:
            menu: Label of the menu holding the entry.
            entry: Label of the entry.
            enabled: New state.
        """
        state = _state(enabled)
        self.menus[menu].entryconfigure(entry, state=state)

    def is_enabled(self, menu: str, entry: str) -> bool:
        """Return whether one entry is enabled.

        Args:
            menu: Label of the menu holding the entry.
            entry: Label of the entry.

        Returns:
            True when the entry can be chosen.
        """
        return str(self.menus[menu].entrycget(entry, "state")) != "disabled"

    def set_accelerator(self, menu: str, entry: str, text: str) -> None:
        """Change the shortcut text shown beside an entry.

        Args:
            menu: Label of the menu holding the entry.
            entry: Label of the entry.
            text: New shortcut text; empty for none.
        """
        self.menus[menu].entryconfigure(entry, accelerator=text)


def color_native_menu(menu: tk.Menu, theme: Theme) -> None:
    """Color a ``tk.Menu`` from the theme, except on macOS.

    macOS draws its menu bar and menus itself and ignores most colors,
    so there the menu keeps the system look.

    Args:
        menu: The menu (the bar or a drop-down).
        theme: Colors.
    """
    if sys.platform == "darwin":
        return
    menu.configure(
        background=theme.panel,
        foreground=theme.text,
        activebackground=theme.hover,
        activeforeground=theme.strong,
        disabledforeground=theme.disabled,
        selectcolor=theme.strong,
        font=FONT_BODY,
        relief="flat",
        borderwidth=1,
        activeborderwidth=0,
    )


def _state(enabled: bool) -> Literal["normal", "disabled"]:
    return "normal" if enabled else "disabled"


def _add_native_entry(drop: tk.Menu, entry: MenuEntry) -> None:
    if entry.command is None:
        drop.add_separator()
        return
    state = _state(entry.enabled)
    if entry.variable is not None:
        drop.add_checkbutton(
            label=entry.label,
            variable=entry.variable,
            command=entry.command,
            accelerator=entry.accelerator,
            state=state,
        )
    else:
        drop.add_command(
            label=entry.label,
            command=entry.command,
            accelerator=entry.accelerator,
            state=state,
        )


class DarkMenuBar:
    """A themed menu bar drawn with frames, ttk buttons and pop-up windows."""

    def __init__(
        self,
        root: tk.Misc,
        theme: Theme,
        menus: Sequence[Menu],
        before: tk.Widget | None = None,
    ) -> None:
        """Build the bar and pack it at the top of ``root``.

        Args:
            root: Window the bar goes in, normally the main window.
            theme: Colors.
            menus: Menus, left to right.
            before: Widget the bar is packed in front of, if any.
        """
        self.root = root
        self.theme = theme
        self.menus = {menu.label: menu for menu in menus}
        self.disabled: set[tuple[str, str]] = {
            (menu.label, entry.label)
            for menu in menus
            for entry in menu.entries
            if not entry.enabled and not entry.separator
        }
        # Shortcut texts changed since the menus were described.
        self.accelerators: dict[tuple[str, str], str] = {}
        self.popup: tk.Toplevel | None = None
        self.open_menu: str | None = None
        self.frame = tk.Frame(root, bg=theme.panel, bd=0, highlightthickness=0)
        if before is None:
            self.frame.pack(fill="x", side="top")
        else:
            self.frame.pack(fill="x", side="top", before=before)
        self.buttons: dict[str, ttk.Button] = {}
        for menu in menus:
            button = ttk.Button(
                self.frame,
                text=menu.label,
                command=partial(self.toggle, menu.label),
                style=MENU_BAR_BUTTON,
                takefocus=False,
            )
            button.pack(side="left")
            self.buttons[menu.label] = button
        root.bind("<Escape>", lambda _e: self.close(), add="+")

    def set_enabled(self, menu: str, entry: str, enabled: bool) -> None:
        """Enable or disable one entry.

        Args:
            menu: Label of the menu holding the entry.
            entry: Label of the entry.
            enabled: New state.

        Raises:
            KeyError: No such menu or entry.
        """
        if not any(e.label == entry for e in self.menus[menu].entries):
            raise KeyError(entry)
        if enabled:
            self.disabled.discard((menu, entry))
        else:
            self.disabled.add((menu, entry))

    def is_enabled(self, menu: str, entry: str) -> bool:
        """Return whether one entry is enabled.

        Args:
            menu: Label of the menu holding the entry.
            entry: Label of the entry.

        Returns:
            True when the entry can be chosen.
        """
        return (menu, entry) not in self.disabled

    def set_accelerator(self, menu: str, entry: str, text: str) -> None:
        """Change the shortcut text shown beside an entry.

        Args:
            menu: Label of the menu holding the entry.
            entry: Label of the entry.
            text: New shortcut text; empty for none.

        Raises:
            KeyError: No such menu or entry.
        """
        if not any(e.label == entry for e in self.menus[menu].entries):
            raise KeyError(entry)
        self.accelerators[menu, entry] = text

    def toggle(self, label: str) -> None:
        """Open a menu, or close it if it is the one already open.

        Args:
            label: Menu label.
        """
        if self.open_menu == label:
            self.close()
        else:
            self.show(label)

    def show(self, label: str) -> tk.Toplevel:
        """Open a menu's drop-down under its bar button.

        Args:
            label: Menu label.

        Returns:
            The drop-down window.
        """
        self.close()
        theme = self.theme
        anchor = self.buttons[label]
        popup = tk.Toplevel(self.root)
        popup.overrideredirect(True)
        popup.configure(bg=theme.panel)
        # A 1-pixel border around the items.
        inner = tk.Frame(
            popup,
            bg=theme.panel,
            bd=0,
            highlightthickness=1,
            highlightbackground=theme.outline,
            highlightcolor=theme.outline,
        )
        inner.pack(fill="both", expand=True)
        for entry in self.menus[label].entries:
            if entry.separator:
                ttk.Separator(inner).pack(fill="x", padx=PAD, pady=GAP)
                continue
            row = ttk.Button(
                inner,
                text=self._entry_text(label, entry),
                command=partial(self.choose, entry),
                style=MENU_ITEM_BUTTON,
                takefocus=False,
            )
            if not self.is_enabled(label, entry.label):
                row.state(["disabled"])
            row.pack(fill="x")
        x = anchor.winfo_rootx()
        y = anchor.winfo_rooty() + anchor.winfo_height()
        popup.geometry(f"+{x}+{y}")
        popup.bind("<Escape>", lambda _e: self.close())
        popup.bind("<FocusOut>", self._on_focus_out)
        popup.lift()
        popup.focus_set()
        self.popup = popup
        self.open_menu = label
        return popup

    def _entry_text(self, menu: str, entry: MenuEntry) -> str:
        mark = ""
        if entry.variable is not None:
            mark = CHECK_MARK if entry.variable.get() else " "
            mark = f"{mark}  "
        accelerator = self.accelerators.get((menu, entry.label), entry.accelerator)
        shortcut = f"    {accelerator}" if accelerator else ""
        return f"{mark}{entry.label}{shortcut}"

    def _on_focus_out(self, _event: tk.Event[tk.Misc]) -> None:
        # Focus can move between the pop-up's own children; close only
        # once it has left the pop-up altogether.
        popup = self.popup
        if popup is None:
            return
        focused = popup.focus_get()
        if focused is None or focused.winfo_toplevel() is not popup:
            self.close()

    def choose(self, entry: MenuEntry) -> None:
        """Close the open menu and run an entry, as a click on it would.

        Args:
            entry: The entry chosen.
        """
        self.close()
        if entry.variable is not None:
            entry.variable.set(not entry.variable.get())
        if entry.command is not None:
            entry.command()

    def close(self) -> None:
        """Close the open drop-down, if any."""
        popup, self.popup, self.open_menu = self.popup, None, None
        if popup is not None:
            popup.destroy()


def use_dark_menu() -> bool:
    """Return whether this platform should get the dark custom menu bar.

    Returns:
        True on Windows.
    """
    return sys.platform == "win32"


def build_menu_bar(
    root: tk.Tk,
    theme: Theme,
    menus: Sequence[Menu],
    dark: bool,
    before: tk.Widget | None = None,
) -> MenuBar:
    """Build the menu bar for the main window.

    Args:
        root: Main window.
        theme: Colors.
        menus: Menus, left to right.
        dark: Build the custom dark bar instead of native menus.
        before: Widget the dark bar is packed in front of, if any.

    Returns:
        The menu bar.
    """
    if dark:
        return DarkMenuBar(root, theme, menus, before)
    return NativeMenuBar(root, theme, menus)
