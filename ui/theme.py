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

# The muted accent set. ``Theme`` takes its accents from here, and every
# canvas color below (board highlights, warnings, replay verdicts, the
# heatmap, chart series and proof graph tiers) is one of these.
ACCENT: Final = "#6F93C2"  # blue: selection, information, sources
SUCCESS: Final = "#6FA67C"  # green: safe, forced, good
CAUTION: Final = "#C49A5C"  # amber: guesses, harder steps
DANGER: Final = "#C46A6A"  # red: mines, fatal moves
PREMISE: Final = "#C2B45E"  # yellow: what a deduction talks about
# The one louder color, for mistakes the flag check found: orange, so
# it is not confused with a mine highlight (red) or a flag (tan).
WARNING: Final = "#E57A3C"
NEUTRAL: Final = "#8C929A"  # gray: cursor, pending moves, selection rings
# Two more chart series, chosen to stay apart from the four accents.
VIOLET: Final = "#A47AB0"
SILVER: Final = "#A8ACB2"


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
    accent: str = ACCENT
    success: str = SUCCESS
    caution: str = CAUTION
    danger: str = DANGER
    flag: str = "#B0946A"
    mark: str = "#8A5252"
    note: str = "#52708A"
    warning: str = WARNING
    mine: str = "#B86A6A"
    cursor: str = NEUTRAL


def _mix(start: str, end: str, share: float) -> str:
    """Blend two hex colors.

    Args:
        start: Color at ``share`` 0.
        end: Color at ``share`` 1.
        share: How far to go from ``start`` to ``end``, in [0, 1].

    Returns:
        Hex color.
    """
    channels = (
        round(int(start[i : i + 2], 16) * (1 - share) + int(end[i : i + 2], 16) * share)
        for i in (1, 3, 5)
    )
    return "#" + "".join(f"{channel:02X}" for channel in channels)


def risk_color(probability: float) -> str:
    """Blend from green (safe) through amber to red (mine).

    Args:
        probability: Mine probability in [0, 1].

    Returns:
        Hex color.
    """
    if probability <= 0.5:
        return _mix(SUCCESS, CAUTION, probability * 2)
    return _mix(CAUTION, DANGER, probability * 2 - 1)


# Outline color and width per highlight layer, drawn in this order.
HIGHLIGHT_PREMISE: Final = (PREMISE, 1)
HIGHLIGHT_SOURCE: Final = (ACCENT, 2)
HIGHLIGHT_SAFE: Final = (SUCCESS, 3)
HIGHLIGHT_MINE: Final = (DANGER, 3)

# Flag check: outline of a flag the numbers disprove, and of a number
# with too many flags around it.
WARN_FLAG: Final = (WARNING, 3)
WARN_NUMBER: Final = (WARNING, 2)

# Puzzles and probability training: the dot on a picked cell.
PICK_COLOR: Final = ACCENT

# Replay window: outline color per kind of move, the outline of a move
# not analyzed yet, and the arrow to the move that should have been
# played.
REPLAY_OPENING: Final = ACCENT
REPLAY_FORCED: Final = SUCCESS
REPLAY_GUESS: Final = CAUTION
REPLAY_FATAL: Final = DANGER
REPLAY_PENDING: Final = NEUTRAL
REPLAY_ARROW: Final = SUCCESS
# Thinking-time heatmap, from a quick move to a long pause: from the
# accent's hue to the danger's, dark enough that clues stay readable.
HEAT_COLORS: Final = ("#27324A", "#33405A", "#4A4560", "#5E4450", "#764A44")

# Charts window: grid lines, axes, and the line colors in series order.
CHART_GRID: Final = "#262A31"
CHART_AXIS: Final = "#6B7280"
CHART_COLORS: Final = (ACCENT, SUCCESS, CAUTION, VIOLET, DANGER, SILVER)
CHART_STREAK_COLORS: Final = (SUCCESS, DANGER)

# Proof graph: node fill per tier (single clue to mine count), edges,
# and the ring around the selected step.
TIER_COLORS: Final = (NEUTRAL, ACCENT, CAUTION, DANGER)
EDGE_COLOR: Final = "#4A505A"
SELECTED_OUTLINE: Final = "#C4C8CE"
