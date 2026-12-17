"""The player's settings, kept in ``settings.json`` next to the statistics.

The file is versioned. A missing, unreadable or other-version file gives
the defaults, and there is no migration code. Inside a file of the right
version a bad value falls back to its default on its own, except the
key bindings, which are all-or-nothing: bindings that do not pass
``Bindings.from_mapping`` (an unknown key, a key used twice) are dropped
together, so a half-valid set can never leave an action unreachable.

``SettingsStore`` holds the current settings and saves them whenever
they change. Saving is atomic: a temporary file is written, then
replaces the real one.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from .bindings import DEFAULT_KEYS, BindingError, Bindings
from .files import write_atomic
from .mouse import MouseOptions

__all__ = [
    "SETTINGS_VERSION",
    "Settings",
    "SettingsStore",
    "load_settings",
    "save_settings",
    "settings_path",
]

SETTINGS_VERSION = 1
MIN_ZOOM = 0.25
MAX_ZOOM = 4.0


@dataclass(frozen=True, slots=True)
class Settings:
    """Everything the player can set.

    Attributes:
        bindings: The keyboard bindings.
        mouse: The mouse options.
        zoom: The board's zoom factor (1.0 is actual size); the UI snaps
            it to the nearest zoom level it has.
        show_ghost: View > Ghost of best run.
        effective_numbers: View > Effective numbers.
        pause_on_focus_loss: Pause when the window loses focus or is
            minimized.
        confirm_assists: Ask before an assist marks the game in
            progress as assisted.
    """

    bindings: Bindings = field(default_factory=Bindings)
    mouse: MouseOptions = field(default_factory=MouseOptions)
    zoom: float = 1.0
    show_ghost: bool = False
    effective_numbers: bool = False
    pause_on_focus_loss: bool = False
    confirm_assists: bool = True

    def to_json(self) -> dict[str, Any]:
        """Write the settings as the file's content.

        Returns:
            A JSON-ready dictionary.
        """
        return {
            "version": SETTINGS_VERSION,
            "bindings": {
                action.value: list(keys) for action, keys in self.bindings.keys.items()
            },
            "mouse": {
                "open_on_release": self.mouse.open_on_release,
                "two_button_chord": self.mouse.two_button_chord,
                "swap_buttons": self.mouse.swap_buttons,
                "cycle_mark": self.mouse.cycle_mark,
            },
            "view": {
                "zoom": self.zoom,
                "show_ghost": self.show_ghost,
                "effective_numbers": self.effective_numbers,
            },
            "pause": {"on_focus_loss": self.pause_on_focus_loss},
            "assist": {"confirm": self.confirm_assists},
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Settings:
        """Read settings, replacing any bad value by its default.

        Args:
            data: Content of a settings file of the current version.

        Returns:
            The settings.
        """
        mouse = _section(data, "mouse")
        view = _section(data, "view")
        pause = _section(data, "pause")
        assist = _section(data, "assist")
        defaults = cls()
        return cls(
            bindings=_bindings(data.get("bindings")),
            mouse=MouseOptions(
                open_on_release=_flag(mouse, "open_on_release"),
                two_button_chord=_flag(mouse, "two_button_chord"),
                swap_buttons=_flag(mouse, "swap_buttons"),
                cycle_mark=_flag(mouse, "cycle_mark"),
            ),
            zoom=_zoom(view.get("zoom"), defaults.zoom),
            show_ghost=_flag(view, "show_ghost"),
            effective_numbers=_flag(view, "effective_numbers"),
            pause_on_focus_loss=_flag(pause, "on_focus_loss"),
            confirm_assists=_flag(assist, "confirm", defaults.confirm_assists),
        )


def _section(data: dict[str, Any], name: str) -> dict[str, Any]:
    section = data.get(name)
    return section if isinstance(section, dict) else {}


def _flag(section: dict[str, Any], name: str, default: bool = False) -> bool:
    value = section.get(name)
    return value if isinstance(value, bool) else default


def _zoom(value: object, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return default
    if not math.isfinite(value) or not MIN_ZOOM <= value <= MAX_ZOOM:
        return default
    return float(value)


def _bindings(data: object) -> Bindings:
    if not isinstance(data, dict):
        return Bindings()
    try:
        keys = {
            action: _keys(data[action.value]) if action.value in data else default
            for action, default in DEFAULT_KEYS.items()
        }
        return Bindings.from_mapping(keys)
    except BindingError, TypeError:
        return Bindings()


def _keys(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(key, str) for key in value):
        raise TypeError("keys must be a list of strings")
    return tuple(value)


def settings_path(stats_path: Path) -> Path:
    """Return where settings are kept for a statistics file.

    Args:
        stats_path: The statistics file (``MS5_STATS`` moves it).

    Returns:
        ``settings.json`` next to it.
    """
    return stats_path.parent / "settings.json"


def load_settings(path: Path) -> Settings:
    """Read the settings file.

    Args:
        path: The settings file.

    Returns:
        The settings; the defaults when the file is missing, unreadable
        or of another version.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["version"] != SETTINGS_VERSION:
            return Settings()
        return Settings.from_json(data)
    except OSError, ValueError, KeyError, TypeError:
        return Settings()


def save_settings(path: Path, settings: Settings) -> None:
    """Write the settings file atomically.

    Args:
        path: The settings file.
        settings: What to write.

    Raises:
        OSError: The file could not be written; any old file is kept.
    """
    data = json.dumps(settings.to_json(), indent=1).encode("utf-8")
    write_atomic(path, data)


class SettingsStore:
    """The current settings, saved whenever they change."""

    def __init__(self, path: Path) -> None:
        """Load the settings.

        Args:
            path: The settings file.
        """
        self.path = path
        self.settings = load_settings(path)

    def update(self, settings: Settings) -> bool:
        """Make new settings current and save them.

        The new settings apply even when saving fails.

        Args:
            settings: The new settings.

        Returns:
            False when the file could not be written.
        """
        if settings == self.settings:
            return True
        self.settings = settings
        try:
            save_settings(self.path, settings)
        except OSError:
            return False
        return True

    def change(
        self,
        *,
        zoom: float | None = None,
        show_ghost: bool | None = None,
        effective_numbers: bool | None = None,
    ) -> bool:
        """Change the view settings and save.

        Args:
            zoom: New zoom factor, if it changes.
            show_ghost: New ghost toggle, if it changes.
            effective_numbers: New effective-numbers toggle, if it changes.

        Returns:
            False when the file could not be written.
        """
        current = self.settings
        return self.update(
            replace(
                current,
                zoom=current.zoom if zoom is None else zoom,
                show_ghost=current.show_ghost if show_ghost is None else show_ghost,
                effective_numbers=(
                    current.effective_numbers
                    if effective_numbers is None
                    else effective_numbers
                ),
            )
        )
