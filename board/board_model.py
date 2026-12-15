from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Board:
    """Represent a fully constructed Minesweeper board."""

    width: int
    height: int
    mines: frozenset[tuple[int, int]]
    clues: tuple[tuple[int, ...], ...]

    @property
    def mine_count(self) -> int:
        """Return the number of mines on the board.

        Returns:
            Total mine count.
        """
        return len(self.mines)
