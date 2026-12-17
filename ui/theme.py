"""Colors and fonts shared by every UI component.

The palette is muted and low-contrast on purpose, so the window sits
quietly beside other dark-mode apps.
"""

from __future__ import annotations

from dataclasses import dataclass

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
    """Window title and colors."""

    title: str = "Minesweeper"
    background: str = "#101114"
    hidden: str = "#1A1D22"
    opened: str = "#262A31"
    outline: str = "#333840"
    text: str = "#9DA2A9"
    flag: str = "#B0946A"
    mark: str = "#8A5252"
    note: str = "#52708A"
    warning: str = "#E0705A"
    mine: str = "#B86A6A"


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
