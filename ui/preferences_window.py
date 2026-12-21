"""The Preferences window: key bindings, mouse options and pausing.

Every change applies at once and is saved by the app. The window only
shows the settings and passes input on: ``game.key_from_event`` names a
key press, ``game.Bindings.rebound`` decides whether it may be used.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from tkinter import ttk
from typing import Any

from game import (
    ACTION_LABELS,
    Action,
    BindingError,
    Bindings,
    MouseOptions,
    Settings,
    key_from_event,
)

from . import widgets
from .theme import GAP, SECTION, Theme

PROMPT = "Press a key (Esc cancels)"
# Width of a key button, in characters: room for the prompt.
KEY_WIDTH = 26
MOUSE_OPTIONS = (
    ("open_on_release", "Open on release instead of on press"),
    ("two_button_chord", "Pressing both buttons chords (clicks then act on release)"),
    ("swap_buttons", "Swap the buttons: left flags, right opens"),
    ("cycle_mark", "Right-click cycles through a safe mark"),
)
PAUSE_OPTION = "Pause when the window loses focus or is minimized"
ASSIST_OPTION = "Ask before an assist marks the game as assisted"


class PreferencesWindow:
    """Rebind keys, set the mouse, pause and assist options, reset the keys."""

    def __init__(
        self,
        root: tk.Tk,
        theme: Theme,
        get_settings: Callable[[], Settings],
        apply: Callable[[Settings], object],
        on_close: Callable[[], None] | None = None,
    ) -> None:
        """Open the window.

        Args:
            root: Main window.
            theme: Colors.
            get_settings: Returns the current settings.
            apply: Makes new settings current (and saves them).
            on_close: Called after the window closes.
        """
        self._get = get_settings
        self._apply = apply
        self._on_close = on_close
        self.capturing: Action | None = None
        self.window = widgets.window(root, theme, "Preferences", on_close=self.close)
        self.message = tk.StringVar(self.window, value="Click a key to change it.")
        self.rows: dict[Action, ttk.Button] = {}
        self.mouse_checks: dict[str, ttk.Checkbutton] = {}
        self._mouse_vars: dict[str, tk.BooleanVar] = {}
        self._pause_var = tk.BooleanVar(self.window)
        self._assist_var = tk.BooleanVar(self.window)
        self._build(theme)
        self.window.bind("<Key>", self.on_key)
        # Escape cancels a key being captured, and otherwise closes.
        self.window.bind("<Escape>", self._escape)
        self.refresh()

    def _build(self, theme: Theme) -> None:
        window = self.window
        keys = widgets.frame(
            widgets.section(window, theme, "Keyboard", first=True), theme
        )
        keys.pack(anchor="w")
        for row, action in enumerate(Action):
            widgets.label(keys, theme, ACTION_LABELS[action]).grid(
                row=row, column=0, sticky="w", padx=(0, SECTION)
            )
            button = widgets.button(
                keys,
                "",
                partial(self.capture, action),
                compact=True,
                width=KEY_WIDTH,
            )
            button.grid(row=row, column=1, sticky="w", pady=(0, GAP))
            self.rows[action] = button
        mouse = widgets.section(window, theme, "Mouse")
        for name, text in MOUSE_OPTIONS:
            variable = tk.BooleanVar(window)
            check = self._check(mouse, text, variable, self._mouse_changed)
            self._mouse_vars[name] = variable
            self.mouse_checks[name] = check
        self.pause_check = self._check(
            widgets.section(window, theme, "Pause"),
            PAUSE_OPTION,
            self._pause_var,
            self._pause_changed,
        )
        self.assist_check = self._check(
            widgets.section(window, theme, "Assists"),
            ASSIST_OPTION,
            self._assist_var,
            self._assist_changed,
        )
        widgets.body_text(
            widgets.section(window, theme),
            theme,
            textvariable=self.message,
            secondary=True,
        )
        self.reset_button, self.close_button = widgets.button_row(
            window,
            theme,
            [("Reset keys to defaults", self.reset_keys)],
            close=self.close,
        )

    def _check(
        self,
        parent: tk.Misc,
        text: str,
        variable: tk.BooleanVar,
        command: Callable[[], None],
    ) -> ttk.Checkbutton:
        check = widgets.check(parent, text, variable, command)
        check.pack(anchor="w")
        return check

    def _escape(self, event: Any) -> str:
        if self.capturing is None:
            self.close()
        else:
            self.on_key(event)
        return "break"

    def refresh(self) -> None:
        """Show the current settings."""
        settings = self._get()
        for action, button in self.rows.items():
            if action is self.capturing:
                button.configure(text=PROMPT)
            else:
                button.configure(text=settings.bindings.labels(action))
        mouse = settings.mouse
        for name, variable in self._mouse_vars.items():
            variable.set(getattr(mouse, name))
        self._pause_var.set(settings.pause_on_focus_loss)
        self._assist_var.set(settings.confirm_assists)

    def capture(self, action: Action) -> None:
        """Wait for the next key press, to bind it to an action.

        Args:
            action: The action to rebind.
        """
        self.capturing = action
        self.message.set(f"{ACTION_LABELS[action]}: press the new key.")
        self.refresh()
        self.window.focus_set()

    def on_key(self, event: Any) -> str | None:
        """Bind the pressed key to the action being rebound, if any.

        Args:
            event: Key event; ``keysym`` and ``state`` are read.

        Returns:
            ``"break"`` while a key is being captured, so Tk does not act
            on it (Tab would move the focus), else None.
        """
        action = self.capturing
        if action is None:
            return None
        if event.keysym == "Escape":
            self.capturing = None
            self.message.set("Canceled.")
            self.refresh()
            return "break"
        spec = key_from_event(event.keysym, int(event.state))
        if spec is None:
            # A modifier alone, or a key that cannot be bound: keep waiting.
            return "break"
        settings = self._get()
        try:
            bindings = settings.bindings.rebound(action, spec)
        except BindingError as error:
            self.message.set(f"{error} Press another key, or Esc to cancel.")
            return "break"
        self.capturing = None
        self._apply(replace(settings, bindings=bindings))
        self.message.set(f"{ACTION_LABELS[action]} is now {bindings.labels(action)}.")
        self.refresh()
        return "break"

    def reset_keys(self) -> None:
        """Give every action its default key again."""
        self.capturing = None
        self._apply(replace(self._get(), bindings=Bindings()))
        self.message.set("Keys reset to their defaults.")
        self.refresh()

    def _mouse_changed(self) -> None:
        options = MouseOptions(
            **{name: var.get() for name, var in self._mouse_vars.items()}
        )
        self._apply(replace(self._get(), mouse=options))
        self.message.set("Mouse options saved.")

    def _pause_changed(self) -> None:
        self._apply(replace(self._get(), pause_on_focus_loss=self._pause_var.get()))
        self.message.set("Pause option saved.")

    def _assist_changed(self) -> None:
        self._apply(replace(self._get(), confirm_assists=self._assist_var.get()))
        self.message.set("Assist option saved.")

    def close(self) -> None:
        """Close the window."""
        self.window.destroy()
        if self._on_close is not None:
            self._on_close()
