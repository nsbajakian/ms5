"""Mouse play's decisions, kept apart from any widgets so they can be tested.

The UI reports each button press and release with the cell under the
pointer; ``MouseController`` answers with what to do. Four options
change the answer:

- *Swapped buttons*: the left button flags and the right one opens, for
  left-handed play.
- *Open on release*: opening waits for the button to come up, and only
  happens if the pointer is still on the cell it went down on, so a
  press can be taken back by dragging away.
- *Two-button chord*: pressing the second button while the first is held
  chords an opened number. To tell that from two single clicks, both
  buttons then act on release instead of on press, and a chord cancels
  the single clicks it was made of.
- *Cycle through a safe mark*: the flag button asks for a cycle instead
  of a flag, and ``Game.cycle`` takes the cell from there.

The middle button steps a cell through safe mark, note and hidden when
it goes down (``Game.cycle_mark``), whatever the options; it takes no
part in chords.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

__all__ = ["Click", "MouseAction", "MouseButton", "MouseController", "MouseOptions"]


class MouseButton(Enum):
    """A physical mouse button."""

    LEFT = "left"
    RIGHT = "right"
    MIDDLE = "middle"


class MouseAction(Enum):
    """What a click does to a cell."""

    OPEN = "open"
    FLAG = "flag"
    CYCLE = "cycle"
    CHORD = "chord"
    MARK = "mark"


@dataclass(frozen=True, slots=True)
class Click:
    """A decision: do ``action`` on ``cell``.

    Attributes:
        action: What to do.
        cell: The cell.
    """

    action: MouseAction
    cell: int


@dataclass(frozen=True, slots=True)
class MouseOptions:
    """The mouse settings.

    Attributes:
        open_on_release: Open when the button comes up, not when it goes
            down.
        two_button_chord: Pressing both buttons chords an opened number.
        swap_buttons: The left button flags and the right one opens.
        cycle_mark: The flag button steps a cell through hidden, flag,
            safe mark and hidden again; the cell's state decides the
            step, so ``CYCLE`` is only a request.
    """

    open_on_release: bool = False
    two_button_chord: bool = False
    swap_buttons: bool = False
    cycle_mark: bool = False


class MouseController:
    """Turn button presses and releases into clicks on cells."""

    def __init__(self, options: MouseOptions | None = None) -> None:
        """Start with no button down.

        Args:
            options: The mouse settings; the defaults if omitted.
        """
        self.options = options or MouseOptions()
        # Cell each held button went down on (None: off the board).
        self._down: dict[MouseAction, int | None] = {}
        self._chorded = False

    def set_options(self, options: MouseOptions) -> None:
        """Change the settings, forgetting any button held down.

        Args:
            options: The new settings.
        """
        self.options = options
        self._down.clear()
        self._chorded = False

    def cancel(self) -> None:
        """Forget any button held down, as when the window loses focus."""
        self.set_options(self.options)

    def _role(self, button: MouseButton) -> MouseAction:
        # Which job a physical button has: the main button opens.
        main = MouseButton.RIGHT if self.options.swap_buttons else MouseButton.LEFT
        return MouseAction.OPEN if button is main else MouseAction.FLAG

    def _on_release(self, role: MouseAction) -> bool:
        options = self.options
        return options.two_button_chord or (
            role is MouseAction.OPEN and options.open_on_release
        )

    def press(
        self, button: MouseButton, cell: int | None, opened: bool
    ) -> Click | None:
        """Report a button going down.

        Args:
            button: The button.
            cell: The cell under the pointer, or None off the board.
            opened: Whether that cell is an opened number, which a chord
                can act on.

        Returns:
            What to do now, or None.
        """
        if button is MouseButton.MIDDLE:
            return None if cell is None else Click(MouseAction.MARK, cell)
        role = self._role(button)
        other = MouseAction.FLAG if role is MouseAction.OPEN else MouseAction.OPEN
        if self.options.two_button_chord and other in self._down:
            self._down[role] = cell
            self._chorded = True
            if cell is not None and opened:
                return Click(MouseAction.CHORD, cell)
            return None
        self._down[role] = cell
        if cell is None or self._on_release(role):
            return None
        return self._click(role, cell)

    def _click(self, role: MouseAction, cell: int) -> Click:
        if role is MouseAction.FLAG and self.options.cycle_mark:
            return Click(MouseAction.CYCLE, cell)
        return Click(role, cell)

    def release(self, button: MouseButton, cell: int | None) -> Click | None:
        """Report a button coming up.

        Args:
            button: The button.
            cell: The cell under the pointer, or None off the board.

        Returns:
            What to do now, or None.
        """
        if button is MouseButton.MIDDLE:
            return None
        role = self._role(button)
        if role not in self._down:
            return None
        pressed = self._down.pop(role)
        chorded = self._chorded
        if not self._down:
            self._chorded = False
        if chorded or pressed is None or pressed != cell or not self._on_release(role):
            return None
        return self._click(role, cell)
