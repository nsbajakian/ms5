"""The thinking-time heatmap of a replay: how long each cell took to open.

A cell is shaded by the pause before the move that opened it, which is
the gap since the previous move on the game clock. Everything here is
pure; the replay window only draws the levels.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from .moves import Move, MoveKind

BUCKETS = 5


def pauses(moves: Sequence[Move]) -> dict[int, float]:
    """Find the pause before the move that opened each cell.

    The first move has no pause, so the cells it opens are left out. A
    move that an undo took back opens nothing any more, and its cells
    get the pause of the move that opens them next, if any.

    Args:
        moves: The game's moves, oldest first; each undo must follow the
            move it takes back.

    Returns:
        Seconds by cell, for every cell open at the end that has a pause.
    """
    result: dict[int, float] = {}
    for index, move in enumerate(moves):
        if move.kind is MoveKind.UNDO:
            for cell in moves[index - 1].opened:
                result.pop(cell, None)
        elif index:
            gap = move.at - moves[index - 1].at
            for cell in move.opened:
                result[cell] = gap
    return result


@dataclass(frozen=True, slots=True)
class Heat:
    """Pauses sorted into shading levels.

    ``levels`` gives each cell a level from 0 (quick) to ``BUCKETS - 1``
    (slow). ``edges`` has ``BUCKETS + 1`` values: level ``i`` covers
    pauses from ``edges[i]`` up to ``edges[i + 1]``, in seconds.
    """

    levels: Mapping[int, int]
    edges: tuple[float, ...]

    @property
    def legend(self) -> tuple[str, ...]:
        """Describe each level for the legend.

        Returns:
            One label per level, such as ``"0.0-0.4 s"``.
        """
        return tuple(
            f"{self.edges[i]:.1f}-{self.edges[i + 1]:.1f} s" for i in range(BUCKETS)
        )


def heat(pause_by_cell: Mapping[int, float]) -> Heat:
    """Sort pauses into levels.

    The levels are spaced on a square-root scale of the longest pause, so
    a few very long pauses do not wash out the rest.

    Args:
        pause_by_cell: Seconds by cell, as ``pauses`` gives.

    Returns:
        The levels and the edges between them.
    """
    longest = max(pause_by_cell.values(), default=0.0)
    edges = tuple(longest * (i / BUCKETS) ** 2 for i in range(BUCKETS + 1))
    levels = {
        cell: sum(1 for edge in edges[1:BUCKETS] if longest and pause >= edge)
        for cell, pause in pause_by_cell.items()
    }
    return Heat(MappingProxyType(levels), edges)
