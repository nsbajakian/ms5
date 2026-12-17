"""Keyboard bindings: the actions, their keys, and the rules for changing them.

A key is written as a *key spec*: optional modifiers, then a base key,
joined by ``+``. Modifiers come in the order ``Mod``, ``Alt``, ``Shift``,
where ``Mod`` is the platform's main modifier (Cmd on macOS, Ctrl
elsewhere), so a settings file moves between machines. The base key is a
lowercase letter, a digit, ``F1``-``F12`` or a Tk key name (``space``,
``Left``, ``plus`` ...). Examples: ``h``, ``Shift+a``, ``Mod+s``, ``F2``.

Shift is part of a spec only for letters and named keys. For keys that
are themselves a shifted symbol (``plus``, ``1``) it is dropped, since it
is implied by the key.

The UI turns a key event into a spec with ``key_from_event`` and asks
``Bindings`` what to do. Changing a key goes through ``Bindings.rebound``,
which refuses a key that another action uses, and a reserved key.
"""

from __future__ import annotations

import string
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum

__all__ = [
    "ACTION_LABELS",
    "CURSOR_STEPS",
    "DEFAULT_KEYS",
    "RESERVED_KEYS",
    "Action",
    "BindingError",
    "Bindings",
    "key_from_event",
    "key_label",
    "normalize_key",
]


class Action(Enum):
    """A keyboard action; the value is its name in the settings file."""

    NEW_GAME = "new_game"
    UNDO = "undo"
    SAVE = "save"
    OPEN_FILE = "open_file"
    HINT = "hint"
    PROBABILITY = "probability"
    AUTO_STEP = "auto_step"
    AUTO_PLAY = "auto_play"
    CURSOR_LEFT = "cursor_left"
    CURSOR_RIGHT = "cursor_right"
    CURSOR_UP = "cursor_up"
    CURSOR_DOWN = "cursor_down"
    OPEN_CELL = "open_cell"
    FLAG_CELL = "flag_cell"
    MARK_CELL = "mark_cell"
    ZOOM_IN = "zoom_in"
    ZOOM_OUT = "zoom_out"
    ZOOM_RESET = "zoom_reset"
    WHY_NOT = "why_not"
    PAUSE = "pause"


ACTION_LABELS: dict[Action, str] = {
    Action.NEW_GAME: "New game",
    Action.UNDO: "Undo losing move",
    Action.SAVE: "Save game",
    Action.OPEN_FILE: "Open game",
    Action.HINT: "Hint",
    Action.PROBABILITY: "Probability overlay",
    Action.AUTO_STEP: "Auto step",
    Action.AUTO_PLAY: "Auto play",
    Action.CURSOR_LEFT: "Cursor left",
    Action.CURSOR_RIGHT: "Cursor right",
    Action.CURSOR_UP: "Cursor up",
    Action.CURSOR_DOWN: "Cursor down",
    Action.OPEN_CELL: "Open or chord at cursor",
    Action.FLAG_CELL: "Flag at cursor",
    Action.MARK_CELL: "Mark the cursor cell",
    Action.ZOOM_IN: "Zoom in",
    Action.ZOOM_OUT: "Zoom out",
    Action.ZOOM_RESET: "Actual size",
    Action.WHY_NOT: "Why not? (then click a cell)",
    Action.PAUSE: "Pause or resume",
}

# How far each cursor action moves the keyboard cursor: (columns, rows).
CURSOR_STEPS: dict[Action, tuple[int, int]] = {
    Action.CURSOR_LEFT: (-1, 0),
    Action.CURSOR_RIGHT: (1, 0),
    Action.CURSOR_UP: (0, -1),
    Action.CURSOR_DOWN: (0, 1),
}

# An action may have several keys by default; rebinding it leaves one.
DEFAULT_KEYS: dict[Action, tuple[str, ...]] = {
    Action.NEW_GAME: ("F2",),
    Action.UNDO: ("Mod+z",),
    Action.SAVE: ("Mod+s",),
    Action.OPEN_FILE: ("Mod+o",),
    Action.HINT: ("h",),
    Action.PROBABILITY: ("p",),
    Action.AUTO_STEP: ("a",),
    Action.AUTO_PLAY: ("Shift+a",),
    Action.CURSOR_LEFT: ("Left",),
    Action.CURSOR_RIGHT: ("Right",),
    Action.CURSOR_UP: ("Up",),
    Action.CURSOR_DOWN: ("Down",),
    Action.OPEN_CELL: ("space", "Return"),
    Action.FLAG_CELL: ("f",),
    Action.MARK_CELL: ("m",),
    Action.ZOOM_IN: ("Mod+plus", "Mod+equal"),
    Action.ZOOM_OUT: ("Mod+minus",),
    Action.ZOOM_RESET: ("Mod+0",),
    Action.WHY_NOT: ("w",),
    Action.PAUSE: ("F3", "Pause"),
}

# Keys the system or the app keeps for itself.
RESERVED_KEYS = frozenset({"Escape", "Mod+q", "Alt+F4", "Alt+Tab"})

_MODIFIERS = ("Mod", "Alt", "Shift")
_MODIFIER_NAMES = {
    "mod": "Mod",
    "ctrl": "Mod",
    "control": "Mod",
    "cmd": "Mod",
    "command": "Mod",
    "alt": "Alt",
    "option": "Alt",
    "opt": "Alt",
    "shift": "Shift",
}
_LETTERS = frozenset(string.ascii_lowercase)
_DIGITS = frozenset(string.digits)
# Keys that are a shifted symbol on their own: Shift is implied.
_SYMBOLS = frozenset(
    {
        "plus",
        "minus",
        "equal",
        "comma",
        "period",
        "slash",
        "semicolon",
        "apostrophe",
        "bracketleft",
        "bracketright",
        "backslash",
        "grave",
    }
)
_NAMED = frozenset(
    {
        "space",
        "Return",
        "Tab",
        "BackSpace",
        "Delete",
        "Escape",
        "Insert",
        "Home",
        "End",
        "Prior",
        "Next",
        "Left",
        "Right",
        "Up",
        "Down",
        "Pause",
        *(f"F{n}" for n in range(1, 13)),
    }
)
_BASE_KEYS = {key.lower(): key for key in _LETTERS | _DIGITS | _SYMBOLS | _NAMED}
# Keypad keys act as the key they stand for.
_KEYSYM_ALIASES = {"KP_Enter": "Return", "KP_Add": "plus", "KP_Subtract": "minus"}

# Modifier bits of a Tk key event's ``state``, per platform.
_SHIFT_BIT = 0x1
_MOD_BITS = {"darwin": 0x8, "win32": 0x4}
_ALT_BITS = {"darwin": 0x10, "win32": 0x20000}
_DEFAULT_MOD_BIT = 0x4  # Control
_DEFAULT_ALT_BIT = 0x8  # Mod1

# How a key is shown to the player.
_SHOWN = {
    "plus": "+",
    "minus": "-",
    "equal": "=",
    "comma": ",",
    "period": ".",
    "slash": "/",
    "semicolon": ";",
    "apostrophe": "'",
    "bracketleft": "[",
    "bracketright": "]",
    "backslash": "\\",
    "grave": "`",
    "Return": "Enter",
    "space": "Space",
    "BackSpace": "Backspace",
    "Prior": "Page Up",
    "Next": "Page Down",
}


class BindingError(ValueError):
    """A key or a set of bindings that cannot be used."""


def normalize_key(text: str) -> str:
    """Write a key in its canonical form.

    Modifier names are case-insensitive, and Ctrl, Control, Cmd and
    Command all mean ``Mod``. A letter is written in lowercase.

    Args:
        text: A key spec, such as ``Ctrl+S`` or ``shift+A``.

    Returns:
        The canonical spec, such as ``Mod+s`` or ``Shift+a``.

    Raises:
        BindingError: The text names no key, repeats a modifier, or
            names a modifier alone.
    """
    *names, base = (part.strip() for part in text.split("+"))
    mods: set[str] = set()
    for name in names:
        modifier = _MODIFIER_NAMES.get(name.lower())
        if modifier is None:
            raise BindingError(f"{name!r} is not a modifier.")
        if modifier in mods:
            raise BindingError(f"{modifier} is repeated.")
        mods.add(modifier)
    key = _BASE_KEYS.get(base.lower())
    if key is None:
        raise BindingError(f"{base!r} is not a key that can be bound.")
    if key in _SYMBOLS or key in _DIGITS:
        mods.discard("Shift")
    return "+".join([*(m for m in _MODIFIERS if m in mods), key])


def key_from_event(keysym: str, state: int, platform: str = sys.platform) -> str | None:
    """Turn a key press into a key spec.

    The Shift bit of the state decides ``Shift+``, not the keysym's case,
    so Caps Lock does not change a key. Lock bits and other modifiers
    are ignored.

    Args:
        keysym: The event's Tk keysym, such as ``a``, ``F2`` or ``Left``.
        state: The event's modifier state.
        platform: ``sys.platform`` value.

    Returns:
        The canonical spec, or None for a modifier key or a key that
        cannot be bound.
    """
    keysym = _KEYSYM_ALIASES.get(keysym, keysym)
    if keysym.lower() not in _BASE_KEYS:
        return None
    parts: list[str] = []
    if state & _MOD_BITS.get(platform, _DEFAULT_MOD_BIT):
        parts.append("Mod")
    if state & _ALT_BITS.get(platform, _DEFAULT_ALT_BIT):
        parts.append("Alt")
    if state & _SHIFT_BIT:
        parts.append("Shift")
    return normalize_key("+".join([*parts, keysym]))


def key_label(spec: str, platform: str = sys.platform) -> str:
    """Write a key for people, as in a menu or the Preferences window.

    Args:
        spec: A canonical key spec.
        platform: ``sys.platform`` value; decides ``Mod`` (Cmd or Ctrl).

    Returns:
        For example ``Cmd+S``, ``Ctrl++``, ``Shift+A`` or ``Enter``.
    """
    *mods, base = spec.split("+")
    names = {"Mod": "Cmd" if platform == "darwin" else "Ctrl"}
    shown = _SHOWN.get(base, base.upper() if base in _LETTERS else base)
    return "+".join([*(names.get(m, m) for m in mods), shown])


def _validated(keys: Mapping[Action, tuple[str, ...]]) -> dict[Action, tuple[str, ...]]:
    # Normalize every key and refuse reserved keys and keys used twice.
    result: dict[Action, tuple[str, ...]] = {}
    owners: dict[str, Action] = {}
    for action in Action:
        normal = tuple(normalize_key(key) for key in keys.get(action, ()))
        if not normal:
            raise BindingError(f"{ACTION_LABELS[action]} has no key.")
        for key in normal:
            if key in RESERVED_KEYS:
                raise BindingError(f"{key_label(key)} is reserved.")
            other = owners.setdefault(key, action)
            if other is not action:
                raise BindingError(
                    f"{key_label(key)} is already used by {ACTION_LABELS[other]}."
                )
        result[action] = normal
    return result


@dataclass(frozen=True, slots=True)
class Bindings:
    """The key of every action. Treat ``keys`` as read-only.

    Attributes:
        keys: For each action, its keys (canonical specs). The first is
            the one menus show.
    """

    keys: Mapping[Action, tuple[str, ...]] = field(
        default_factory=lambda: dict(DEFAULT_KEYS)
    )

    @classmethod
    def from_mapping(cls, keys: Mapping[Action, tuple[str, ...]]) -> Bindings:
        """Check and normalize a full set of bindings.

        Args:
            keys: Keys by action; every action needs at least one.

        Returns:
            The bindings.

        Raises:
            BindingError: An action has no key, a key is reserved or
                invalid, or two actions use the same key.
        """
        return cls(_validated(keys))

    def action_for(self, spec: str) -> Action | None:
        """Find the action a key triggers.

        Args:
            spec: A canonical key spec.

        Returns:
            The action, or None when the key is free.
        """
        for action, keys in self.keys.items():
            if spec in keys:
                return action
        return None

    def label(self, action: Action, platform: str = sys.platform) -> str:
        """Write an action's main key for people.

        Args:
            action: The action.
            platform: ``sys.platform`` value.

        Returns:
            For example ``Ctrl+S``.
        """
        return key_label(self.keys[action][0], platform)

    def labels(self, action: Action, platform: str = sys.platform) -> str:
        """Write all of an action's keys for people.

        Args:
            action: The action.
            platform: ``sys.platform`` value.

        Returns:
            The labels joined by ``, ``.
        """
        return ", ".join(key_label(key, platform) for key in self.keys[action])

    def rebound(self, action: Action, key: str) -> Bindings:
        """Give an action a new key, replacing all its keys.

        Args:
            action: The action.
            key: The new key; any spelling ``normalize_key`` accepts.

        Returns:
            New bindings.

        Raises:
            BindingError: The key is invalid or reserved, or another
                action already uses it.
        """
        key = normalize_key(key)
        owner = self.action_for(key)
        if owner is not None and owner is not action:
            raise BindingError(
                f"{key_label(key)} is already used by {ACTION_LABELS[owner]}."
            )
        return Bindings.from_mapping({**self.keys, action: (key,)})
