"""Building blocks every window is made of.

Windows build their content from these helpers and pass no colors,
fonts or paddings of their own, so every window looks and is laid out
the same way. Controls are ttk widgets styled by ``ui.style``; frames,
labels and text panels are plain ``tk`` widgets colored from ``Theme``.

Layout convention: content is stacked top to bottom with ``pack``.
``section``, ``body_text`` and ``button_row`` pack themselves (with the
standard spacing); the other helpers return an unpacked widget.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Sequence
from tkinter import ttk
from typing import Final

from generator import Level

from .darkmode import enable_dark_title_bar
from .style import COMPACT_BUTTON, PRIMARY_BUTTON
from .theme import (
    FONT_BODY,
    FONT_HEADING,
    FONT_MONO,
    FONT_SMALL,
    GAP,
    PAD,
    SECTION,
    Theme,
)

# Width in pixels at which body text wraps.
WRAP: Final = 440
CLOSE: Final = "Close"
# The levels as options for a ``Choice``, by display name.
LEVELS: Final = tuple((level.value.title(), level) for level in Level)


def window(
    parent: tk.Misc,
    theme: Theme,
    title: str,
    *,
    on_close: Callable[[], None] | None = None,
    resizable: bool = False,
    transient: bool = True,
) -> tk.Toplevel:
    """Open a top-level window in the app's style.

    It has the theme's background and a dark title bar (on Windows),
    and Escape closes it as the window manager's close button does.

    Args:
        parent: The window it belongs to, normally the main window.
        theme: Colors.
        title: Title bar text.
        on_close: Called to close it; ``destroy`` when omitted.
        resizable: Whether the user may resize it.
        transient: Keep it above ``parent`` (a dialog), rather than a
            window of its own.

    Returns:
        The new window.
    """
    top = tk.Toplevel(parent)
    top.title(title)
    top.configure(bg=theme.background)
    top.resizable(resizable, resizable)
    if transient:
        top.transient(parent.winfo_toplevel())
    close = on_close if on_close is not None else top.destroy
    top.protocol("WM_DELETE_WINDOW", close)
    top.bind("<Escape>", lambda _event: close())
    enable_dark_title_bar(top)
    return top


def frame(parent: tk.Misc, theme: Theme) -> tk.Frame:
    """Make a plain frame on the window's background, to group widgets.

    Args:
        parent: Containing widget.
        theme: Colors.

    Returns:
        The frame, not packed.
    """
    return tk.Frame(parent, bg=theme.background)


def label(
    parent: tk.Misc,
    theme: Theme,
    text: str = "",
    *,
    textvariable: tk.StringVar | None = None,
    font: str = FONT_BODY,
    secondary: bool = False,
    wrap: int = 0,
) -> tk.Label:
    """Make a left-aligned label.

    Args:
        parent: Containing widget.
        theme: Colors.
        text: Fixed text; ignored when ``textvariable`` is given.
        textvariable: Variable the label follows.
        font: One of the named fonts in ``ui.theme``.
        secondary: Use the dimmer caption color.
        wrap: Wrap width in pixels; 0 does not wrap.

    Returns:
        The label, not packed.
    """
    widget = tk.Label(
        parent,
        text=text,
        bg=theme.background,
        fg=theme.secondary if secondary else theme.text,
        font=font,
        justify="left",
        anchor="w",
        wraplength=wrap,
        padx=0,
        pady=0,
    )
    if textvariable is not None:
        widget.configure(textvariable=textvariable)
    return widget


def heading(
    parent: tk.Misc,
    theme: Theme,
    text: str = "",
    *,
    textvariable: tk.StringVar | None = None,
) -> tk.Label:
    """Make a section heading.

    Args:
        parent: Containing widget.
        theme: Colors.
        text: Heading text; ignored when ``textvariable`` is given.
        textvariable: Variable the heading follows.

    Returns:
        The label, not packed.
    """
    widget = label(parent, theme, text, textvariable=textvariable, font=FONT_HEADING)
    widget.configure(fg=theme.strong)
    return widget


def section(
    parent: tk.Misc, theme: Theme, title: str | None = None, *, first: bool = False
) -> tk.Frame:
    """Add a section: an optional heading over a frame for its content.

    Args:
        parent: Containing widget, laid out with ``pack``.
        theme: Colors.
        title: Heading text, or None for a section without one.
        first: The first section of a window, which needs no gap above.

    Returns:
        The section's frame (packed); put its content in it.
    """
    frame = tk.Frame(parent, bg=theme.background)
    frame.pack(fill="x", padx=PAD, pady=(PAD if first else SECTION, 0))
    if title is not None:
        heading(frame, theme, title).pack(fill="x", pady=(0, GAP))
    return frame


def body_text(
    parent: tk.Misc,
    theme: Theme,
    text: str = "",
    *,
    textvariable: tk.StringVar | None = None,
    secondary: bool = False,
    wrap: int = WRAP,
) -> tk.Label:
    """Add a wrapped paragraph.

    Args:
        parent: Containing widget, laid out with ``pack``.
        theme: Colors.
        text: The paragraph; ignored when ``textvariable`` is given.
        textvariable: Variable the paragraph follows.
        secondary: Dimmer, smaller text for notes and captions.
        wrap: Wrap width in pixels.

    Returns:
        The label (packed).
    """
    widget = label(
        parent,
        theme,
        text,
        textvariable=textvariable,
        font=FONT_SMALL if secondary else FONT_BODY,
        secondary=secondary,
        wrap=wrap,
    )
    widget.pack(fill="x", pady=(0, GAP))
    return widget


def table(
    parent: tk.Frame, theme: Theme, rows: Sequence[Sequence[str]]
) -> list[list[tk.Label]]:
    """Fill a frame with a table, replacing what it held.

    The first row is the header, in the caption color. The first column
    is left-aligned and the others right-aligned, so columns of numbers
    line up.

    Args:
        parent: A frame (from ``frame``) that holds only the table.
        theme: Colors.
        rows: The header, then one sequence of cell texts per row.

    Returns:
        The cells' labels, row by row.
    """
    for child in parent.winfo_children():
        child.destroy()
    cells: list[list[tk.Label]] = []
    for r, values in enumerate(rows):
        line = []
        for c, value in enumerate(values):
            cell = label(parent, theme, value, secondary=r == 0)
            cell.grid(
                row=r,
                column=c,
                padx=(0 if c == 0 else PAD, 0),
                pady=(0, GAP if r == 0 else 0),
                sticky="e" if c else "w",
            )
            line.append(cell)
        cells.append(line)
    return cells


def button(
    parent: tk.Misc,
    text: str,
    command: Callable[[], object],
    *,
    primary: bool = False,
    compact: bool = False,
    width: int | None = None,
) -> ttk.Button:
    """Make a button.

    Args:
        parent: Containing widget.
        text: Label; end it with "..." when it opens another window.
        command: Called on click.
        primary: Mark it as the window's main action.
        compact: No vertical padding, for a bar with little height.
        width: Width in characters, or None to fit the label.

    Returns:
        The button, not packed.
    """
    widget = ttk.Button(parent, text=text, command=command)
    if primary:
        widget.configure(style=PRIMARY_BUTTON)
    elif compact:
        widget.configure(style=COMPACT_BUTTON)
    if width is not None:
        widget.configure(width=width)
    return widget


def button_row(
    parent: tk.Misc,
    theme: Theme,
    actions: Sequence[tuple[str, Callable[[], object]]] = (),
    *,
    close: Callable[[], object] | None = None,
    close_text: str = CLOSE,
    primary: bool = False,
) -> list[ttk.Button]:
    """Add the row of buttons at the bottom of a window, right-aligned.

    The actions come in the order given, then the close button, which
    is always last.

    Args:
        parent: The window, laid out with ``pack``.
        theme: Colors.
        actions: ``(label, command)`` per action button.
        close: Closes the window; no close button when None.
        close_text: The close button's label, such as "Quit".
        primary: The first action is the window's main action.

    Returns:
        The buttons, left to right.
    """
    row = tk.Frame(parent, bg=theme.background)
    row.pack(side="bottom", fill="x", padx=PAD, pady=(SECTION, PAD))
    buttons = [
        button(row, text, command, primary=primary and i == 0)
        for i, (text, command) in enumerate(actions)
    ]
    if close is not None:
        buttons.append(button(row, close_text, close))
    for widget in reversed(buttons):
        widget.pack(side="right", padx=(GAP, 0))
    return buttons


def check(
    parent: tk.Misc,
    text: str,
    variable: tk.BooleanVar,
    command: Callable[[], object] | None = None,
) -> ttk.Checkbutton:
    """Make a check box.

    Args:
        parent: Containing widget.
        text: Label.
        variable: Holds whether it is checked.
        command: Called after each change, if given.

    Returns:
        The check box, not packed.
    """
    widget = ttk.Checkbutton(parent, text=text, variable=variable)
    if command is not None:
        widget.configure(command=command)
    return widget


def radio(
    parent: tk.Misc,
    text: str,
    value: str,
    variable: tk.StringVar,
    command: Callable[[], object] | None = None,
) -> ttk.Radiobutton:
    """Make a radio button, one of a group sharing ``variable``.

    Args:
        parent: Containing widget.
        text: Label.
        value: What ``variable`` holds while it is chosen.
        variable: Shared by the group.
        command: Called after the user chooses it, if given.

    Returns:
        The radio button, not packed.
    """
    widget = ttk.Radiobutton(parent, text=text, value=value, variable=variable)
    if command is not None:
        widget.configure(command=command)
    return widget


def entry(parent: tk.Misc, variable: tk.StringVar, *, width: int = 20) -> ttk.Entry:
    """Make a one-line text field.

    Args:
        parent: Containing widget.
        variable: Holds the text.
        width: Width in characters.

    Returns:
        The field, not packed.
    """
    return ttk.Entry(parent, textvariable=variable, width=width)


def spin_box(
    parent: tk.Misc,
    variable: tk.StringVar,
    low: int,
    high: int,
    *,
    width: int = 4,
) -> ttk.Spinbox:
    """Make a field for a whole number, with up and down arrows.

    Args:
        parent: Containing widget.
        variable: Holds the number as text.
        low: Smallest value the arrows reach.
        high: Largest value the arrows reach.
        width: Width in characters.

    Returns:
        The field, not packed.
    """
    return ttk.Spinbox(
        parent, from_=low, to=high, increment=1, width=width, textvariable=variable
    )


class Slider:
    """A horizontal ``ttk.Scale`` over the whole numbers 0 to ``high``.

    ``on_change`` gets each whole number the user drags it to, once;
    ``set`` moves it from code without calling ``on_change``.
    """

    def __init__(
        self,
        parent: tk.Misc,
        high: int,
        on_change: Callable[[int], object],
        *,
        length: int = 240,
    ) -> None:
        """Build the slider (not packed), at 0.

        Args:
            parent: Containing widget.
            high: The largest value.
            on_change: Called with the new value when the user moves it.
            length: Length in pixels.
        """
        self._on_change = on_change
        self._value = 0
        self._quiet = False
        self.widget = ttk.Scale(
            parent, from_=0, to=max(high, 0), length=length, command=self._moved
        )

    def _moved(self, value: str) -> None:
        number = round(float(value))
        if self._quiet or number == self._value:
            return
        self._value = number
        self._on_change(number)

    def get(self) -> int:
        """Return the value shown.

        Returns:
            The whole number the slider is at.
        """
        return self._value

    def enable(self, enabled: bool) -> None:
        """Let the user drag the slider, or gray it out.

        Args:
            enabled: Whether the user may drag it.
        """
        self.widget.state(["!disabled"] if enabled else ["disabled"])

    def set(self, value: int) -> None:
        """Move the slider without calling ``on_change``.

        Args:
            value: The whole number to show.
        """
        self._value = value
        self._quiet = True
        try:
            self.widget.set(value)
        finally:
            self._quiet = False


class Choice[T]:
    """A drop-down choice that shows labels and yields values.

    A read-only ``ttk.Combobox`` in place of ``tk.OptionMenu``: the user
    sees display names (such as "Beginner") and the code gets values
    (such as ``Level.BEGINNER``).
    """

    def __init__(
        self,
        parent: tk.Misc,
        options: Sequence[tuple[str, T]],
        value: T,
        on_change: Callable[[T], object] | None = None,
        *,
        width: int | None = None,
    ) -> None:
        """Build the combo box (not packed).

        Args:
            parent: Containing widget.
            options: ``(label, value)`` per option, in menu order.
            value: The value chosen at first; must be one of the options.
            on_change: Called with the new value after the user picks
                one.
            width: Width in characters; by default the longest label.

        Raises:
            ValueError: ``options`` is empty or ``value`` is not in it.
        """
        if not options:
            raise ValueError("a choice needs at least one option")
        self._labels = [text for text, _ in options]
        self._values = [v for _, v in options]
        self._on_change = on_change
        self.variable = tk.StringVar(parent, value=self._label_of(value))
        self.widget = ttk.Combobox(
            parent,
            textvariable=self.variable,
            values=self._labels,
            state="readonly",
            width=width if width is not None else max(map(len, self._labels)) + 1,
        )
        self.widget.bind("<<ComboboxSelected>>", self._selected)

    def set_options(self, options: Sequence[tuple[str, T]], value: T) -> None:
        """Replace the options, without calling ``on_change``.

        Args:
            options: ``(label, value)`` per option, in menu order.
            value: The value to show; must be one of the options.

        Raises:
            ValueError: ``options`` is empty or ``value`` is not in it.
        """
        if not options:
            raise ValueError("a choice needs at least one option")
        self._labels = [text for text, _ in options]
        self._values = [v for _, v in options]
        self.widget.configure(values=self._labels)
        self.set(value)

    def enable(self, enabled: bool) -> None:
        """Let the user choose, or gray the choice out.

        Args:
            enabled: Whether the user may choose.
        """
        self.widget.configure(state="readonly" if enabled else "disabled")

    def _label_of(self, value: T) -> str:
        return self._labels[self._values.index(value)]

    def _selected(self, _event: object = None) -> None:
        self.widget.selection_clear()
        if self._on_change is not None:
            self._on_change(self.get())

    def get(self) -> T:
        """Return the chosen value.

        Returns:
            The value of the label on show.
        """
        return self._values[self._labels.index(self.variable.get())]

    def set(self, value: T) -> None:
        """Show a value without calling ``on_change``.

        Args:
            value: One of the option values.
        """
        self.variable.set(self._label_of(value))


def text_panel(
    parent: tk.Misc, theme: Theme, *, height: int = 4, width: int = 60
) -> tk.Text:
    """Make a read-only, word-wrapped text panel in the body font.

    Change its text with ``set_text``.

    Args:
        parent: Containing widget.
        theme: Colors.
        height: Height in lines.
        width: Width in characters.

    Returns:
        The panel, not packed.
    """
    return tk.Text(
        parent,
        height=height,
        width=width,
        wrap="word",
        font=FONT_BODY,
        bg=theme.panel,
        fg=theme.text,
        insertbackground=theme.text,
        selectbackground=theme.hover,
        selectforeground=theme.strong,
        relief="flat",
        borderwidth=0,
        highlightthickness=1,
        highlightbackground=theme.outline,
        highlightcolor=theme.outline,
        padx=PAD,
        pady=GAP + 2,
        spacing1=1,
        spacing3=1,
        state="disabled",
        cursor="arrow",
    )


def set_text(panel: tk.Text, text: str) -> None:
    """Replace a read-only text panel's text.

    Args:
        panel: A panel from ``text_panel``.
        text: The new text.
    """
    panel.configure(state="normal")
    panel.delete("1.0", "end")
    panel.insert("1.0", text)
    panel.configure(state="disabled")


def list_box(
    parent: tk.Misc,
    theme: Theme,
    *,
    height: int = 10,
    width: int = 40,
    fixed: bool = True,
) -> tk.Listbox:
    """Make a list of lines to pick from.

    The fixed-width font keeps columns laid out with spaces lined up;
    a list of plain names uses the body font.

    Args:
        parent: Containing widget.
        theme: Colors.
        height: Height in lines.
        width: Width in characters.
        fixed: Use the fixed-width font.

    Returns:
        The list, not packed.
    """
    return tk.Listbox(
        parent,
        height=height,
        width=width,
        font=FONT_MONO if fixed else FONT_BODY,
        bg=theme.panel,
        fg=theme.text,
        selectbackground=theme.hover,
        selectforeground=theme.strong,
        activestyle="none",
        relief="flat",
        borderwidth=0,
        highlightthickness=1,
        highlightbackground=theme.outline,
        highlightcolor=theme.outline,
    )


def scrolled(
    widget: tk.Text | tk.Listbox | tk.Canvas, *, horizontal: bool = False
) -> list[ttk.Scrollbar]:
    """Lay out a widget with scroll bars in its own frame.

    The widget's parent must be a frame that holds nothing else; the
    widget and its scroll bars are put in it with ``grid``, and the
    widget takes up any space the frame is given.

    Args:
        widget: The widget to scroll.
        horizontal: Add a horizontal scroll bar too.

    Returns:
        The scroll bars: vertical, then horizontal if asked for.
    """
    frame = widget.nametowidget(widget.winfo_parent())
    widget.grid(row=0, column=0, sticky="nsew")
    vertical = ttk.Scrollbar(frame, orient="vertical", command=widget.yview)
    vertical.grid(row=0, column=1, sticky="ns")
    widget.configure(yscrollcommand=vertical.set)
    bars = [vertical]
    if horizontal:
        across = ttk.Scrollbar(frame, orient="horizontal", command=widget.xview)
        across.grid(row=1, column=0, sticky="ew")
        widget.configure(xscrollcommand=across.set)
        bars.append(across)
    frame.grid_rowconfigure(0, weight=1)
    frame.grid_columnconfigure(0, weight=1)
    return bars
