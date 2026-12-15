from __future__ import annotations

from collections.abc import Iterable

_OFFSETS = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))


def build_clues(
    width: int, height: int, mines: Iterable[tuple[int, int]]
) -> tuple[tuple[int, ...], ...]:
    """Build clue values for a mine layout.

    Args:
        width: Board width.
        height: Board height.
        mines: Coordinates containing mines.

    Returns:
        Two-dimensional clue grid where mines are represented
        by -1.
    """
    mine_set = frozenset(mines)

    rows: list[tuple[int, ...]] = []

    for y in range(height):
        row: list[int] = []

        for x in range(width):
            if (x, y) in mine_set:
                row.append(-1)
                continue

            count = 0

            for dx, dy in _OFFSETS:
                nx = x + dx
                ny = y + dy

                if 0 <= nx < width and 0 <= ny < height and (nx, ny) in mine_set:
                    count += 1

            row.append(count)

        rows.append(tuple(row))

    return tuple(rows)
