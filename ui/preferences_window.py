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

from .darkmode import enable_dark_title_bar
from .theme import Theme

PROMPT = "Press a key (Esc cancels)"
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
        self.window = tk.Toplevel(root)
        self.window.title("Preferences")
        self.window.configure(bg=theme.background)
        self.window.resizable(False, False)
        enable_dark_title_bar(self.window)
        self.message = tk.StringVar(value="Click a key to change it.")
        self.rows: dict[Action, tk.Button] = {}
        self.mouse_checks: dict[str, tk.Checkbutton] = {}
        self._mouse_vars: dict[str, tk.BooleanVar] = {}
        self._pause_var = tk.BooleanVar(self.window)
        self._assist_var = tk.BooleanVar(self.window)
        self._build(theme)
        self.window.bind("<Key>", self.on_key)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    def _label(self, parent: tk.Misc, theme: Theme, **options: Any) -> tk.Label:
        return tk.Label(
            parent, bg=theme.background, fg=theme.text, anchor="w", **options
        )

    def _build(self, theme: Theme) -> None:
        window = self.window
        self._label(window, theme, text="Keyboard", font=("TkDefaultFont", 12)).pack(
            padx=12, pady=(12, 4), anchor="w"
        )
        grid = tk.Frame(window, bg=theme.background)
        grid.pack(padx=12, anchor="w")
        for row, action in enumerate(Action):
            self._label(grid, theme, text=ACTION_LABELS[action]).grid(
                row=row, column=0, sticky="w", padx=(0, 16)
            )
            button = tk.Button(grid, width=22, command=partial(self.capture, action))
            button.grid(row=row, column=1, sticky="w", pady=1)
            self.rows[action] = button
        self._label(window, theme, text="Mouse", font=("TkDefaultFont", 12)).pack(
            padx=12, pady=(12, 4), anchor="w"
        )
        for name, text in MOUSE_OPTIONS:
            variable = tk.BooleanVar(window)
            check = self._check(theme, text, variable, self._mouse_changed)
            self._mouse_vars[name] = variable
            self.mouse_checks[name] = check
        self._label(window, theme, text="Pause", font=("TkDefaultFont", 12)).pack(
            padx=12, pady=(12, 4), anchor="w"
        )
        self.pause_check = self._check(
            theme, PAUSE_OPTION, self._pause_var, self._pause_changed
        )
        self._label(window, theme, text="Assists", font=("TkDefaultFont", 12)).pack(
            padx=12, pady=(12, 4), anchor="w"
        )
        self.assist_check = self._check(
            theme, ASSIST_OPTION, self._assist_var, self._assist_changed
        )
        self._label(window, theme, textvariable=self.message, wraplength=380).pack(
            padx=12, pady=(12, 4), anchor="w"
        )
        buttons = tk.Frame(window, bg=theme.background)
        buttons.pack(padx=12, pady=(4, 12), anchor="e")
        self.reset_button = tk.Button(
            buttons, text="Reset keys to defaults", command=self.reset_keys
        )
        self.reset_button.pack(side="left", padx=(0, 8))
        self.close_button = tk.Button(buttons, text="Close", command=self.close)
        self.close_button.pack(side="left")

    def _check(
        self,
        theme: Theme,
        text: str,
        variable: tk.BooleanVar,
        command: Callable[[], None],
    ) -> tk.Checkbutton:
        check = tk.Checkbutton(
            self.window,
            text=text,
            variable=variable,
            command=command,
            bg=theme.background,
            fg=theme.text,
            selectcolor=theme.hidden,
            activebackground=theme.background,
            activeforeground=theme.text,
            anchor="w",
        )
        check.pack(padx=12, anchor="w")
        return check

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
