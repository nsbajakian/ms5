"""Pure helpers behind the board overlays that read the player's flags.

Both work from what the player can see (the opened cells and the flags),
never from the mine layout:

- ``effective_numbers`` is the View > Effective numbers option. It is
  not an assist, since it only does the subtraction the player could do.
- ``flag_warnings`` is the Assist > Warn on wrong flags option. It uses
  the solver's conclusions, so it counts as an assist.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from board import Grid

__all__ = ["FlagWarnings", "effective_numbers", "flag_warnings"]


def effective_numbers(
    grid: Grid, revealed: Mapping[int, int], flags: Collection[int]
) -> dict[int, int]:
    """Subtract each opened number's adjacent flags from its clue.

    Safe marks do not count. A negative result means there are more flags
    around the number than its clue allows.

    Args:
        grid: Board geometry.
        revealed: Clue of each opened cell.
        flags: Flagged cells.

    Returns:
        The clue minus the adjacent flags, for each opened number (a clue
        above zero); also for an opened zero that has a flag next to it.
    """
    result: dict[int, int] = {}
    for cell, clue in revealed.items():
        value = clue - sum(1 for n in grid.neighbors(cell) if n in flags)
        if clue or value:
            result[cell] = value
    return result


@dataclass(frozen=True, slots=True)
class FlagWarnings:
    """What the flag check found wrong.

    Attributes:
        wrong_flags: Flagged cells that the opened numbers prove safe.
        over_flagged: Opened numbers with more adjacent flags than their
            clue.
    """

    wrong_flags: frozenset[int]
    over_flagged: frozenset[int]

    @property
    def empty(self) -> bool:
        """Report whether nothing was found.

        Returns:
            True when both sets are empty.
        """
        return not (self.wrong_flags or self.over_flagged)


def flag_warnings(
    grid: Grid,
    revealed: Mapping[int, int],
    flags: Collection[int],
    proven_safe: Collection[int],
) -> FlagWarnings:
    """Find the flags that the opened cells contradict.

    Args:
        grid: Board geometry.
        revealed: Clue of each opened cell.
        flags: Flagged cells.
        proven_safe: Hidden cells that the opened numbers prove safe.

    Returns:
        The flags on proven-safe cells and the numbers with too many
        flags around them.
    """
    over = frozenset(
        cell
        for cell, value in effective_numbers(grid, revealed, flags).items()
        if value < 0
    )
    return FlagWarnings(frozenset(flags) & frozenset(proven_safe), over)
