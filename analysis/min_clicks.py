"""The fewest clicks that open every safe cell of a board, without flags."""

from __future__ import annotations

from board import Board


def minimum_clicks(board: Board) -> int:
    """Count the clicks a perfect player needs to open every safe cell.

    A click on a zero cell opens its whole opening: the connected region
    of zero cells and the numbers on its border. Every opening therefore
    costs one click, and each safe numbered cell that touches no zero
    cell costs one more. Chords are not needed: they only open cells that
    a click would have opened anyway.

    Args:
        board: The board.

    Returns:
        The minimum number of clicks; 0 for a board with no safe cell.
    """
    grid = board.grid
    safe = [c for c in grid.cells() if not board.is_mine(c)]
    zeros = {c for c in safe if board.clue(c) == 0}
    seen: set[int] = set()
    openings = 0
    for start in sorted(zeros):
        if start in seen:
            continue
        openings += 1
        seen.add(start)
        stack = [start]
        while stack:
            for neighbor in grid.neighbors(stack.pop()):
                if neighbor in zeros and neighbor not in seen:
                    seen.add(neighbor)
                    stack.append(neighbor)
    covered = seen.union(*(grid.neighbors(c) for c in seen))
    alone = sum(1 for c in safe if c not in covered)
    return openings + alone


def efficiency(minimum: int, clicks: int) -> float | None:
    """Divide the minimum clicks by the clicks a player made.

    Args:
        minimum: The board's minimum number of clicks.
        clicks: Reveals and chords the player made.

    Returns:
        The ratio, or None when the player made no click.
    """
    return minimum / clicks if clicks else None
