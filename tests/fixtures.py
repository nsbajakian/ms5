"""Hand-built boards used across test modules."""

from __future__ import annotations

from board import Board, Grid

# 3x3, mines in the top corners. Clicking cell 7 opens rows 1-2:
#   * ? *      cells 0 1 2
#   1 2 1      cells 3 4 5
#   0 0 0      cells 6 7 8
# The 1-2-1 pattern (two Subset steps, then Zero) solves it.
ONE_TWO_ONE = Board(Grid(3, 3), frozenset({0, 2}))
ONE_TWO_ONE_CLICK = 7

# 4x1, mine at cell 0. Clicking cell 3 opens 3, 2 and 1 (clue 1);
# Full then proves cell 0 a mine.
LINE = Board(Grid(4, 1), frozenset({0}))
LINE_CLICK = 3

# 2x2, mine at cell 0. Clicking cell 3 shows a 1 touching all three
# unknown cells: a genuine guess.
COIN = Board(Grid(2, 2), frozenset({0}))
COIN_CLICK = 3
