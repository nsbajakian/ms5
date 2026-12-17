"""Key specs, key events and the binding rules."""

from __future__ import annotations

import pytest

from game import (
    ACTION_LABELS,
    CURSOR_STEPS,
    Action,
    BindingError,
    Bindings,
    key_from_event,
    key_label,
    normalize_key,
)
from game.bindings import DEFAULT_KEYS, RESERVED_KEYS


@pytest.mark.parametrize(
    ("text", "spec"),
    [
        ("a", "a"),
        ("A", "a"),
        ("Ctrl+S", "Mod+s"),
        ("cmd+s", "Mod+s"),
        ("Control+Command+s", None),
        ("shift+ctrl+Z", "Mod+Shift+z"),
        ("Shift+Alt+Mod+a", "Mod+Alt+Shift+a"),
        ("option+f2", "Alt+F2"),
        ("f2", "F2"),
        ("SPACE", "space"),
        ("return", "Return"),
        ("Left", "Left"),
        ("Shift+Left", "Shift+Left"),
        ("Shift+plus", "plus"),
        ("Mod+Shift+1", "Mod+1"),
        (" Mod + plus ", "Mod+plus"),
    ],
)
def test_normalize(text: str, spec: str | None) -> None:
    if spec is None:
        with pytest.raises(BindingError, match="repeated"):
            normalize_key(text)
    else:
        assert normalize_key(text) == spec


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "not a key"),
        ("Shift", "not a key"),
        ("Ctrl+", "not a key"),
        ("Hyper+a", "not a modifier"),
        ("F13", "not a key"),
        ("ab", "not a key"),
    ],
)
def test_normalize_refuses(text: str, message: str) -> None:
    with pytest.raises(BindingError, match=message):
        normalize_key(text)


def test_normalizing_is_idempotent() -> None:
    for keys in DEFAULT_KEYS.values():
        for key in keys:
            assert normalize_key(key) == key


@pytest.mark.parametrize(
    ("keysym", "state", "platform", "spec"),
    [
        ("a", 0, "linux", "a"),
        ("A", 0, "linux", "a"),  # Caps Lock alone: no Shift
        ("A", 0x1, "linux", "Shift+a"),
        ("a", 0x1 | 0x2, "linux", "Shift+a"),  # Shift with Caps Lock
        ("s", 0x4, "linux", "Mod+s"),
        ("s", 0x4 | 0x10, "linux", "Mod+s"),  # Num Lock is not a modifier
        ("s", 0x8, "linux", "Alt+s"),
        ("s", 0x8, "darwin", "Mod+s"),  # Command
        ("s", 0x10, "darwin", "Alt+s"),  # Option
        ("s", 0x4, "win32", "Mod+s"),
        ("s", 0x20000, "win32", "Alt+s"),
        ("plus", 0x4 | 0x1, "linux", "Mod+plus"),
        ("KP_Add", 0x4, "linux", "Mod+plus"),
        ("KP_Subtract", 0, "linux", "minus"),
        ("KP_Enter", 0, "linux", "Return"),
        ("F2", 0, "linux", "F2"),
        ("Left", 0x1, "linux", "Shift+Left"),
        ("Shift_L", 0x1, "linux", None),
        ("Control_L", 0x4, "linux", None),
        ("Caps_Lock", 0, "linux", None),
        ("odiaeresis", 0, "linux", None),
    ],
)
def test_key_from_event(
    keysym: str, state: int, platform: str, spec: str | None
) -> None:
    assert key_from_event(keysym, state, platform) == spec


def test_key_from_event_defaults_to_this_platform() -> None:
    assert key_from_event("a", 0) == "a"


@pytest.mark.parametrize(
    ("spec", "platform", "label"),
    [
        ("Mod+s", "darwin", "Cmd+S"),
        ("Mod+s", "linux", "Ctrl+S"),
        ("Mod+plus", "linux", "Ctrl++"),
        ("Shift+a", "linux", "Shift+A"),
        ("F2", "linux", "F2"),
        ("Return", "linux", "Enter"),
        ("space", "linux", "Space"),
        ("Alt+Left", "win32", "Alt+Left"),
        ("Mod+0", "linux", "Ctrl+0"),
    ],
)
def test_key_label(spec: str, platform: str, label: str) -> None:
    assert key_label(spec, platform) == label


def test_every_action_has_a_label_and_a_default() -> None:
    assert set(ACTION_LABELS) == set(Action) == set(DEFAULT_KEYS)
    assert set(CURSOR_STEPS) == {
        Action.CURSOR_LEFT,
        Action.CURSOR_RIGHT,
        Action.CURSOR_UP,
        Action.CURSOR_DOWN,
    }
    assert sorted(CURSOR_STEPS.values()) == [(-1, 0), (0, -1), (0, 1), (1, 0)]


def test_defaults_are_valid() -> None:
    assert Bindings.from_mapping(DEFAULT_KEYS) == Bindings()
    assert not any(k in RESERVED_KEYS for keys in DEFAULT_KEYS.values() for k in keys)


def test_default_keys_match_the_old_shortcuts() -> None:
    bindings = Bindings()
    for spec, action in [
        ("F2", Action.NEW_GAME),
        ("h", Action.HINT),
        ("a", Action.AUTO_STEP),
        ("Shift+a", Action.AUTO_PLAY),
        ("space", Action.OPEN_CELL),
        ("Return", Action.OPEN_CELL),
        ("f", Action.FLAG_CELL),
        ("Mod+plus", Action.ZOOM_IN),
        ("Mod+equal", Action.ZOOM_IN),
        ("Mod+z", Action.UNDO),
    ]:
        assert bindings.action_for(spec) is action
    assert bindings.action_for("x") is None
    assert bindings.action_for("Mod+h") is None


def test_labels() -> None:
    bindings = Bindings()
    assert bindings.label(Action.ZOOM_IN, "linux") == "Ctrl++"
    assert bindings.labels(Action.ZOOM_IN, "darwin") == "Cmd++, Cmd+="
    assert bindings.labels(Action.HINT, "linux") == "H"


def test_rebound() -> None:
    changed = Bindings().rebound(Action.HINT, "Ctrl+H")
    assert changed.keys[Action.HINT] == ("Mod+h",)
    assert changed.action_for("h") is None
    assert changed.action_for("Mod+h") is Action.HINT
    assert Bindings().keys[Action.HINT] == ("h",)  # the original is unchanged


def test_rebound_replaces_every_key_of_the_action() -> None:
    changed = Bindings().rebound(Action.OPEN_CELL, "o")
    assert changed.keys[Action.OPEN_CELL] == ("o",)
    assert changed.action_for("Return") is None


def test_rebound_to_the_same_key_is_allowed() -> None:
    assert Bindings().rebound(Action.HINT, "H") == Bindings()


def test_rebound_refuses_a_conflict() -> None:
    with pytest.raises(BindingError, match=r"P is already used by Probability"):
        Bindings().rebound(Action.HINT, "p")
    # An alias of another action counts too.
    with pytest.raises(BindingError, match="already used by Open or chord"):
        Bindings().rebound(Action.HINT, "Return")


def test_a_modifier_makes_a_different_key() -> None:
    assert Bindings().rebound(Action.HINT, "Shift+p").action_for("Shift+p")


@pytest.mark.parametrize("key", ["Escape", "Ctrl+Q", "alt+f4", "Alt+Tab"])
def test_rebound_refuses_a_reserved_key(key: str) -> None:
    with pytest.raises(BindingError, match="reserved"):
        Bindings().rebound(Action.HINT, key)


def test_rebound_refuses_an_invalid_key() -> None:
    with pytest.raises(BindingError, match="not a key"):
        Bindings().rebound(Action.HINT, "banana")


def test_from_mapping_needs_every_action() -> None:
    keys = dict(DEFAULT_KEYS)
    del keys[Action.HINT]
    with pytest.raises(BindingError, match="Hint has no key"):
        Bindings.from_mapping(keys)
    keys[Action.HINT] = ()
    with pytest.raises(BindingError, match="Hint has no key"):
        Bindings.from_mapping(keys)


def test_from_mapping_refuses_a_key_used_twice() -> None:
    keys = {**DEFAULT_KEYS, Action.HINT: ("p",)}
    with pytest.raises(BindingError, match="already used by Hint"):
        Bindings.from_mapping(keys)


def test_from_mapping_normalizes() -> None:
    keys = {**DEFAULT_KEYS, Action.SAVE: ("Ctrl+S",)}
    assert Bindings.from_mapping(keys).keys[Action.SAVE] == ("Mod+s",)
