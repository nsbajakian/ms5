"""Mouse decisions: open on release, two-button chord, swapped buttons."""

from __future__ import annotations

from game import Click, MouseAction, MouseButton, MouseController, MouseOptions

LEFT, RIGHT = MouseButton.LEFT, MouseButton.RIGHT
OPEN, FLAG, CHORD = MouseAction.OPEN, MouseAction.FLAG, MouseAction.CHORD


def controller(**options: bool) -> MouseController:
    return MouseController(MouseOptions(**options))


def test_defaults_act_on_press() -> None:
    mouse = MouseController()
    assert mouse.press(LEFT, 3, False) == Click(OPEN, 3)
    assert mouse.release(LEFT, 3) is None
    assert mouse.press(RIGHT, 4, False) == Click(FLAG, 4)
    assert mouse.release(RIGHT, 4) is None


def test_a_press_off_the_board_does_nothing() -> None:
    mouse = MouseController()
    assert mouse.press(LEFT, None, False) is None
    assert mouse.release(LEFT, None) is None


def test_a_release_without_a_press_does_nothing() -> None:
    assert controller(open_on_release=True).release(LEFT, 3) is None


def test_default_buttons_do_not_chord_together() -> None:
    mouse = MouseController()
    assert mouse.press(LEFT, 3, True) == Click(OPEN, 3)
    assert mouse.press(RIGHT, 3, True) == Click(FLAG, 3)


def test_open_on_release() -> None:
    mouse = controller(open_on_release=True)
    assert mouse.press(LEFT, 3, False) is None
    assert mouse.release(LEFT, 3) == Click(OPEN, 3)


def test_open_on_release_is_cancelled_by_dragging_away() -> None:
    mouse = controller(open_on_release=True)
    assert mouse.press(LEFT, 3, False) is None
    assert mouse.release(LEFT, 4) is None
    assert mouse.press(LEFT, 3, False) is None
    assert mouse.release(LEFT, None) is None
    assert mouse.press(LEFT, None, False) is None
    assert mouse.release(LEFT, 3) is None


def test_open_on_release_still_flags_on_press() -> None:
    mouse = controller(open_on_release=True)
    assert mouse.press(RIGHT, 5, False) == Click(FLAG, 5)
    assert mouse.release(RIGHT, 5) is None


def test_swapped_buttons() -> None:
    mouse = controller(swap_buttons=True)
    assert mouse.press(LEFT, 3, False) == Click(FLAG, 3)
    assert mouse.release(LEFT, 3) is None
    assert mouse.press(RIGHT, 3, False) == Click(OPEN, 3)
    assert mouse.release(RIGHT, 3) is None


def test_swapped_buttons_open_on_release_follows_the_opening_button() -> None:
    mouse = controller(swap_buttons=True, open_on_release=True)
    assert mouse.press(LEFT, 3, False) == Click(FLAG, 3)
    assert mouse.press(RIGHT, 3, False) is None
    assert mouse.release(RIGHT, 3) == Click(OPEN, 3)


def test_single_clicks_act_on_release_with_two_button_chord() -> None:
    mouse = controller(two_button_chord=True)
    assert mouse.press(LEFT, 3, False) is None
    assert mouse.release(LEFT, 3) == Click(OPEN, 3)
    assert mouse.press(RIGHT, 4, False) is None
    assert mouse.release(RIGHT, 4) == Click(FLAG, 4)


def test_both_buttons_chord_an_opened_number() -> None:
    mouse = controller(two_button_chord=True)
    assert mouse.press(LEFT, 3, True) is None
    assert mouse.press(RIGHT, 3, True) == Click(CHORD, 3)
    # Neither release acts, in either order.
    assert mouse.release(LEFT, 3) is None
    assert mouse.release(RIGHT, 3) is None
    # The chord is over: single clicks work again.
    assert mouse.press(LEFT, 5, False) is None
    assert mouse.release(LEFT, 5) == Click(OPEN, 5)


def test_both_buttons_start_with_either_button() -> None:
    mouse = controller(two_button_chord=True)
    assert mouse.press(RIGHT, 3, True) is None
    assert mouse.press(LEFT, 3, True) == Click(CHORD, 3)
    assert mouse.release(RIGHT, 3) is None
    assert mouse.release(LEFT, 3) is None


def test_both_buttons_on_a_hidden_cell_do_nothing() -> None:
    mouse = controller(two_button_chord=True)
    assert mouse.press(LEFT, 3, False) is None
    assert mouse.press(RIGHT, 3, False) is None
    assert mouse.release(LEFT, 3) is None
    assert mouse.release(RIGHT, 3) is None


def test_both_buttons_off_the_board_do_nothing() -> None:
    mouse = controller(two_button_chord=True)
    assert mouse.press(LEFT, 3, True) is None
    assert mouse.press(RIGHT, None, True) is None
    assert mouse.release(RIGHT, None) is None
    assert mouse.release(LEFT, 3) is None


def test_two_button_chord_with_swapped_buttons() -> None:
    mouse = controller(two_button_chord=True, swap_buttons=True)
    assert mouse.press(RIGHT, 3, True) is None
    assert mouse.press(LEFT, 3, True) == Click(CHORD, 3)


def test_cancel_forgets_held_buttons() -> None:
    mouse = controller(two_button_chord=True)
    mouse.press(LEFT, 3, True)
    mouse.cancel()
    assert mouse.press(RIGHT, 4, True) is None  # not a chord
    assert mouse.release(RIGHT, 4) == Click(FLAG, 4)
    assert mouse.release(LEFT, 3) is None


def test_set_options_applies_at_once() -> None:
    mouse = MouseController()
    assert mouse.press(LEFT, 3, False) == Click(OPEN, 3)
    mouse.set_options(MouseOptions(swap_buttons=True))
    assert mouse.options.swap_buttons
    assert mouse.press(LEFT, 3, False) == Click(FLAG, 3)


def test_the_flag_button_cycles_when_asked() -> None:
    mouse = controller(cycle_mark=True)
    assert mouse.press(RIGHT, 5, False) == Click(MouseAction.CYCLE, 5)
    assert mouse.release(RIGHT, 5) is None
    assert mouse.press(LEFT, 5, False) == Click(OPEN, 5)


def test_cycling_follows_swapped_buttons_and_acts_on_release_for_chords() -> None:
    mouse = controller(cycle_mark=True, swap_buttons=True, two_button_chord=True)
    assert mouse.press(LEFT, 3, False) is None
    assert mouse.release(LEFT, 3) == Click(MouseAction.CYCLE, 3)


def test_the_middle_button_marks_on_press_whatever_the_options() -> None:
    middle = MouseButton.MIDDLE
    for options in (
        {},
        {"swap_buttons": True, "two_button_chord": True, "open_on_release": True},
        {"cycle_mark": True},
    ):
        mouse = controller(**options)
        assert mouse.press(middle, 6, False) == Click(MouseAction.MARK, 6)
        assert mouse.release(middle, 6) is None
        assert mouse.press(middle, None, False) is None


def test_the_middle_button_takes_no_part_in_a_chord() -> None:
    mouse = controller(two_button_chord=True)
    assert mouse.press(LEFT, 3, True) is None
    assert mouse.press(MouseButton.MIDDLE, 3, True) == Click(MouseAction.MARK, 3)
    assert mouse.release(LEFT, 3) == Click(OPEN, 3)
