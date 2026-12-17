"""The menu bar: native Tk menus, or a dark custom bar on Windows.

The menus are described once as data (``Menu`` and ``MenuEntry``) and
built by one of two classes with the same small interface:

- ``NativeMenuBar`` uses ``tk.Menu``. It is the default on macOS, where
  it becomes the system menu bar, and on Linux.
- ``DarkMenuBar`` draws its own bar and drop-downs from frames and
  buttons, because Windows always draws ``tk.Menu`` bars in the light
  system colors, which clash with the dark theme.
"""

from __future__ import annotations

import sys
import tkinter as tk
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Literal, Protocol

from .theme import Theme

__all__ = [
    "SEPARATOR",
    "DarkMenuBar",
    "Menu",
    "MenuBar",
    "MenuEntry",
    "NativeMenuBar",
    "build_menu_bar",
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

    def __init__(self, root: tk.Tk, menus: Sequence[Menu]) -> None:
        """Build the menus and attach them to ``root``.

        Args:
            root: Main window.
            menus: Menus, left to right.
        """
        self.bar = tk.Menu(root)
        self.menus: dict[str, tk.Menu] = {}
        for menu in menus:
            drop = tk.Menu(self.bar, tearoff=False)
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


@dataclass(frozen=True, slots=True)
class _Palette:
    bar: str
    menu: str
    border: str
    hover: str
    text: str
    disabled: str

    @classmethod
    def from_theme(cls, theme: Theme) -> _Palette:
        return cls(
            bar=theme.hidden,
            menu=theme.hidden,
            border=theme.outline,
            hover=theme.opened,
            text=theme.text,
            disabled=theme.outline,
        )


class DarkMenuBar:
    """A themed menu bar drawn with frames, buttons and pop-up windows."""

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
        self.palette = _Palette.from_theme(theme)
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
        self.frame = tk.Frame(root, bg=self.palette.bar, bd=0, highlightthickness=0)
        if before is None:
            self.frame.pack(fill="x", side="top")
        else:
            self.frame.pack(fill="x", side="top", before=before)
        self.buttons: dict[str, tk.Button] = {}
        for menu in menus:
            button = self._button(self.frame, self.palette.bar, 4)
            button.configure(
                text=menu.label,
                command=partial(self.toggle, menu.label),
            )
            button.pack(side="left")
            self.buttons[menu.label] = button
        root.bind("<Escape>", lambda _e: self.close(), add="+")

    def _button(self, parent: tk.Misc, background: str, pady: int) -> tk.Button:
        palette = self.palette
        return tk.Button(
            parent,
            bg=background,
            fg=palette.text,
            activebackground=palette.hover,
            activeforeground=palette.text,
            disabledforeground=palette.disabled,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            padx=10,
            pady=pady,
        )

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
        palette = self.palette
        anchor = self.buttons[label]
        popup = tk.Toplevel(self.root)
        popup.overrideredirect(True)
        # A 1-pixel border around the items.
        popup.configure(bg=palette.border, padx=1, pady=1)
        inner = tk.Frame(popup, bg=palette.menu, bd=0, highlightthickness=0)
        inner.pack(fill="both", expand=True)
        for entry in self.menus[label].entries:
            if entry.separator:
                tk.Frame(inner, bg=palette.border, height=1).pack(
                    fill="x", padx=8, pady=2
                )
                continue
            row = self._button(inner, palette.menu, 2)
            row.configure(
                text=self._entry_text(label, entry),
                anchor="w",
                justify="left",
                command=partial(self.choose, entry),
                state=_state(self.is_enabled(label, entry.label)),
            )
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
        theme: Colors, used by the dark bar.
        menus: Menus, left to right.
        dark: Build the custom dark bar instead of native menus.
        before: Widget the dark bar is packed in front of, if any.

    Returns:
        The menu bar.
    """
    if dark:
        return DarkMenuBar(root, theme, menus, before)
    return NativeMenuBar(root, menus)
