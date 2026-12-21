"""Colors, fonts and spacing shared by every UI component.

The palette is muted and low-contrast on purpose, so the window sits
quietly beside other dark-mode apps. Windows take every color from
``Theme``, every font from the named fonts below (created by
``ui.style.install``) and every padding from the spacing constants;
``tools/audit_style.py`` reports styling written anywhere else.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

# Spacing in pixels: between related controls, around a window's
# content, and between sections.
GAP: Final = 4
PAD: Final = 8
SECTION: Final = 16

# Named Tk fonts, created by ``ui.style.install``. Sizes are in points,
# so Tk scales them with the screen's DPI.
FONT_BODY: Final = "ms5.body"
FONT_SMALL: Final = "ms5.small"
FONT_HEADING: Final = "ms5.heading"
FONT_TITLE: Final = "ms5.title"
FONT_MONO: Final = "ms5.mono"
# Name: (base font whose family is used, size in points, weight).
FONTS: Final = {
    FONT_BODY: ("TkDefaultFont", 11, "normal"),
    FONT_SMALL: ("TkDefaultFont", 10, "normal"),
    FONT_HEADING: ("TkDefaultFont", 12, "bold"),
    FONT_TITLE: ("TkDefaultFont", 14, "bold"),
    FONT_MONO: ("TkFixedFont", 11, "normal"),
}

NUMBER_COLORS = {
    1: "#7891B0",
    2: "#76A07E",
    3: "#B07A7A",
    4: "#9384AE",
    5: "#B0946A",
    6: "#6FA39C",
    7: "#A8ACB2",
    8: "#7C8086",
}

# Outline color and width per highlight layer, drawn in this order.
HIGHLIGHT_PREMISE = ("#E0C341", 1)
HIGHLIGHT_SOURCE = ("#6CA6FF", 2)
HIGHLIGHT_SAFE = ("#6FCF7F", 3)
HIGHLIGHT_MINE = ("#FF5C5C", 3)

# Flag check: outline of a flag the numbers disprove, and of a number
# with too many flags around it.
WARN_FLAG = ("#FF5C5C", 3)
WARN_NUMBER = ("#FF5C5C", 2)

# Replay window: outline color per kind of move, and the arrow to the
# move that should have been played.
REPLAY_OPENING = "#6CA6FF"
REPLAY_FORCED = "#6FCF7F"
REPLAY_GUESS = "#FFB347"
REPLAY_FATAL = "#FF5C5C"
REPLAY_ARROW = "#6FCF7F"
# Thinking-time heatmap, from a quick move to a long pause.
HEAT_COLORS = ("#2D3B52", "#3F4F6B", "#6A5A72", "#9A5F5F", "#C26A4A")


@dataclass(frozen=True, slots=True)
class Theme:
    """Window title and colors.

    Surfaces, from the window behind everything to a pressed button:
    ``background``, ``panel`` (text panels, lists, input fields),
    ``raised`` (button faces), ``hover`` and ``pressed``, with
    ``outline`` for borders. Text comes in three strengths: ``strong``
    (headings), ``text`` and ``secondary`` (captions, axes), plus
    ``disabled``. The accents are one muted set that every feature
    draws from: ``accent`` (selection, focus, information), ``success``,
    ``caution`` and ``danger``. ``hidden``, ``opened`` and the rest are
    the board's own colors; ``cursor`` outlines the keyboard cursor.
    """

    title: str = "Minesweeper"
    background: str = "#101114"
    panel: str = "#16181C"
    raised: str = "#22262C"
    hover: str = "#2B3037"
    pressed: str = "#343A42"
    hidden: str = "#1A1D22"
    opened: str = "#262A31"
    outline: str = "#333840"
    strong: str = "#C4C8CE"
    text: str = "#9DA2A9"
    secondary: str = "#6B7280"
    disabled: str = "#4A505A"
    accent: str = "#6F93C2"
    success: str = "#6FA67C"
    caution: str = "#C49A5C"
    danger: str = "#C46A6A"
    flag: str = "#B0946A"
    mark: str = "#8A5252"
    note: str = "#52708A"
    warning: str = "#E0705A"
    mine: str = "#B86A6A"
    cursor: str = "#8C929A"


def risk_color(probability: float) -> str:
    """Blend from green (safe) to red (mine).

    Args:
        probability: Mine probability in [0, 1].

    Returns:
        Hex color.
    """
    red = int(80 + 175 * probability)
    green = int(80 + 175 * (1 - probability))
    return f"#{red:02X}{green:02X}60"


# Charts window: grid lines, axes, and the line colors in series order.
CHART_GRID = "#262A31"
CHART_AXIS = "#6B7280"
CHART_COLORS = ("#6CA6FF", "#6FCF7F", "#FFB347", "#B48CFF", "#FF7A7A", "#4FD1C5")
CHART_STREAK_COLORS = ("#6FCF7F", "#FF7A7A")
