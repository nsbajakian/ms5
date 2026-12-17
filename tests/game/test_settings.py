"""The settings file: defaults, loading, saving and the store."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from game import Action, Bindings, MouseOptions, Settings, SettingsStore, settings_path
from game.settings import SETTINGS_VERSION, load_settings, save_settings


def custom() -> Settings:
    return Settings(
        bindings=Bindings().rebound(Action.HINT, "Ctrl+Shift+h"),
        mouse=MouseOptions(
            open_on_release=True, two_button_chord=True, cycle_mark=True
        ),
        zoom=1.5,
        show_ghost=True,
        effective_numbers=True,
        pause_on_focus_loss=True,
        confirm_assists=False,
    )


def test_defaults() -> None:
    settings = Settings()
    assert settings.bindings == Bindings()
    assert settings.mouse == MouseOptions()
    assert (settings.zoom, settings.show_ghost, settings.pause_on_focus_loss) == (
        1.0,
        False,
        False,
    )
    assert settings.confirm_assists


def test_settings_sit_next_to_the_statistics() -> None:
    assert settings_path(Path("/data/ms5/stats.json")) == Path(
        "/data/ms5/settings.json"
    )


def test_missing_file_gives_the_defaults(tmp_path: Path) -> None:
    assert load_settings(tmp_path / "none.json") == Settings()


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "settings.json"
    save_settings(path, custom())
    assert load_settings(path) == custom()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == SETTINGS_VERSION
    assert data["bindings"]["hint"] == ["Mod+Shift+h"]


def test_saving_leaves_no_temporary_file(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    save_settings(path, custom())
    save_settings(path, Settings())
    assert os.listdir(tmp_path) == ["settings.json"]


@pytest.mark.parametrize(
    "text",
    ["", "not json", "[]", "5", "null", '{"version": 99}', '{"mouse": {}}'],
)
def test_unreadable_or_other_version_gives_the_defaults(
    tmp_path: Path, text: str
) -> None:
    path = tmp_path / "settings.json"
    path.write_text(text, encoding="utf-8")
    assert load_settings(path) == Settings()


def test_a_directory_instead_of_a_file_gives_the_defaults(tmp_path: Path) -> None:
    assert load_settings(tmp_path) == Settings()


def write(path: Path, **data: Any) -> Path:
    path.write_text(json.dumps({"version": SETTINGS_VERSION, **data}), "utf-8")
    return path


def test_an_empty_current_file_gives_the_defaults(tmp_path: Path) -> None:
    assert load_settings(write(tmp_path / "s.json")) == Settings()


def test_bad_sections_and_values_fall_back_one_by_one(tmp_path: Path) -> None:
    path = write(
        tmp_path / "s.json",
        mouse={"open_on_release": True, "swap_buttons": "yes"},
        view=[1, 2],
        pause=7,
        assist={"confirm": "no"},
    )
    settings = load_settings(path)
    assert settings.mouse == MouseOptions(open_on_release=True)
    assert settings.zoom == 1.0
    assert not settings.show_ghost and not settings.pause_on_focus_loss
    assert settings.confirm_assists


def test_turning_the_assist_question_off_is_kept(tmp_path: Path) -> None:
    path = write(tmp_path / "s.json", assist={"confirm": False})
    assert not load_settings(path).confirm_assists


@pytest.mark.parametrize(
    ("zoom", "expected"),
    [
        (1.5, 1.5),
        (2, 2.0),
        (0.25, 0.25),
        (4.0, 4.0),
        (0.1, 1.0),
        (9, 1.0),
        (True, 1.0),
        ("1.5", 1.0),
        (None, 1.0),
        (float("nan"), 1.0),
        (float("inf"), 1.0),
    ],
)
def test_zoom_values(tmp_path: Path, zoom: object, expected: float) -> None:
    path = write(tmp_path / "s.json", view={"zoom": zoom})
    assert load_settings(path).zoom == expected


def test_loaded_bindings_are_normalized_and_missing_actions_get_defaults(
    tmp_path: Path,
) -> None:
    path = write(
        tmp_path / "s.json",
        bindings={"hint": ["Ctrl+H"], "no_such_action": ["x"]},
    )
    bindings = load_settings(path).bindings
    assert bindings.keys[Action.HINT] == ("Mod+h",)
    assert bindings.keys[Action.SAVE] == Bindings().keys[Action.SAVE]


@pytest.mark.parametrize(
    "bindings",
    [
        {"hint": ["p"]},  # used by the overlay
        {"hint": ["Escape"]},  # reserved
        {"hint": ["banana"]},
        {"hint": []},
        {"hint": "h"},
        {"hint": [1]},
        {"hint": None},
        [],
        "h",
    ],
)
def test_bad_bindings_give_the_default_bindings(
    tmp_path: Path, bindings: object
) -> None:
    path = write(tmp_path / "s.json", bindings=bindings, mouse={"swap_buttons": True})
    settings = load_settings(path)
    assert settings.bindings == Bindings()
    assert settings.mouse.swap_buttons  # the rest of the file is kept


def test_store_loads_and_saves_changes(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    store = SettingsStore(path)
    assert store.settings == Settings()
    assert store.update(custom())
    assert store.settings == custom()
    assert SettingsStore(path).settings == custom()


def test_store_does_not_write_an_unchanged_settings(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    assert store.update(Settings())
    assert not store.path.exists()


def test_store_change_updates_the_view_settings(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    assert store.change(zoom=1.3)
    assert store.change(show_ghost=True)
    assert store.change(effective_numbers=True)
    assert store.settings == replace(
        Settings(), zoom=1.3, show_ghost=True, effective_numbers=True
    )
    assert SettingsStore(store.path).settings == store.settings


def test_store_keeps_the_new_settings_when_saving_fails(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory", encoding="utf-8")
    store = SettingsStore(blocker / "settings.json")
    assert not store.change(zoom=2.0)
    assert store.settings.zoom == 2.0
