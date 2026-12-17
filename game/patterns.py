"""The pattern library: named positions that teach one rule each.

A pattern is a small position written as rows of text, one symbol per
cell, separated by spaces:

- a digit is an open cell showing that number;
- ``*`` is a hidden mine and ``.`` a hidden safe cell, which the
  pattern does not decide;
- ``m`` is a hidden mine and ``s`` a hidden safe cell that the pattern
  proves: its *conclusion*.

The board's edges are walls. ``parse`` checks that every digit is the
number the mines give and that no open 0 touches a hidden cell (play
would have opened it). The solver may decide more cells than the
conclusion, since a wall can settle cells beside the pattern; the
conclusion is what the pattern is about. The tests check every pattern
against the solver: its rule proves the conclusion and the rules below
it do not.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from board import Board, Grid
from solver import Rule

from .positions import Position

OPEN_DIGITS: Final = frozenset("012345678")
HIDDEN: Final = frozenset("*.ms")


@dataclass(frozen=True, slots=True)
class Pattern:
    """A named position, what it proves and the rule that proves it."""

    name: str
    rule: Rule
    text: str
    position: Position
    safe: frozenset[int]
    mines: frozenset[int]

    @property
    def conclusion(self) -> frozenset[int]:
        """Return every cell the pattern decides.

        Returns:
            Safe cells and mines together.
        """
        return self.safe | self.mines


def parse(name: str, rule: Rule, text: str, rows: tuple[str, ...]) -> Pattern:
    """Build a pattern from its rows of symbols.

    Args:
        name: The pattern's name.
        rule: The rule that proves its conclusion.
        text: Why the conclusion holds.
        rows: One string per row, top first, symbols separated by spaces.

    Returns:
        The pattern.

    Raises:
        ValueError: The rows are empty or ragged, a symbol is unknown, a
            digit is not the number the mines give, an open 0 touches a
            hidden cell, or nothing is concluded.
    """
    cells = [row.split() for row in rows]
    if not cells or not cells[0] or any(len(row) != len(cells[0]) for row in cells):
        raise ValueError(f"{name}: the rows must be non-empty and the same length")
    grid = Grid(len(cells[0]), len(cells))
    shown: dict[int, int] = {}
    mines: set[int] = set()
    safe: set[int] = set()
    proven_mines: set[int] = set()
    for y, row in enumerate(cells):
        for x, symbol in enumerate(row):
            cell = grid.cell(x, y)
            if symbol in OPEN_DIGITS:
                shown[cell] = int(symbol)
            elif symbol not in HIDDEN:
                raise ValueError(f"{name}: unknown symbol {symbol!r}")
            if symbol in "*m":
                mines.add(cell)
            if symbol == "m":
                proven_mines.add(cell)
            elif symbol == "s":
                safe.add(cell)
    board = Board(grid, frozenset(mines))
    opened = frozenset(shown)
    for cell, number in shown.items():
        if board.clue(cell) != number:
            raise ValueError(f"{name}: a {number} should be a {board.clue(cell)}")
        if number == 0 and not opened.issuperset(grid.neighbors(cell)):
            raise ValueError(f"{name}: an open 0 touches a hidden cell")
    if not safe and not proven_mines:
        raise ValueError(f"{name}: the pattern concludes nothing")
    return Pattern(
        name,
        rule,
        text,
        Position(board, opened),
        frozenset(safe),
        frozenset(proven_mines),
    )


PATTERNS: Final[tuple[Pattern, ...]] = (
    parse(
        "The satisfied 1",
        Rule.ZERO,
        "The 1 in the corner has one hidden cell, so that cell is its "
        "mine. The 1 beside it touches the same mine, so it needs no more: "
        "its other hidden cell is safe.",
        ("* . * .", "* 3 s *", "1 1 1 1"),
    ),
    parse(
        "The satisfied 2 at the wall",
        Rule.ZERO,
        "The 2 against the wall has only two hidden cells, so both are "
        "mines. The next 2 touches both of them, so its third cell is safe.",
        ("* . * . *", "* * s . *", "2 2 1 1 1"),
    ),
    parse(
        "Two at the wall",
        Rule.FULL,
        "A 2 against the wall with only two hidden cells: both are mines.",
        ("* . * . *", "m m . * .", "2 2 2 1 1"),
    ),
    parse(
        "Three in the corner",
        Rule.FULL,
        "A 3 in the corner has exactly three hidden cells around it, so "
        "all three are mines.",
        (". * . .", "m m . *", "3 m 3 1"),
    ),
    parse(
        "1-1 at the wall",
        Rule.SUBSET,
        "The 1 against the wall puts its mine in one of its two cells. The "
        "next 1 sees those two cells and one more, and its mine is already "
        "among the two, so the third cell is safe.",
        ("* . * . * .", "* . s * . *", "1 1 1 1 2 1"),
    ),
    parse(
        "1-2 at the wall",
        Rule.SUBSET,
        "The 1 against the wall has one mine in its two cells. The 2 sees "
        "those two and one more, and can find only one mine among the two, "
        "so its third cell is a mine.",
        ("* . * . * .", ". * m . * .", "1 2 2 2 1 1"),
    ),
    parse(
        "1-2-1 between walls",
        Rule.SUBSET,
        "Each 1 sees two of the 2's three cells, with one mine among them. "
        "So the 2's other cell on each side is a mine, and the middle cell "
        "is safe.",
        ("* . *", "m s m", "1 2 1"),
    ),
    parse(
        "1-2-2-1 between walls",
        Rule.SUBSET,
        "Each 1 has one mine among its two cells, so the 2 next to it needs "
        "its other mine in the cell the 1 cannot see. Both middle cells are "
        "mines and the end cells are safe.",
        ("* . * .", "s m m s", "1 2 2 1"),
    ),
    parse(
        "1-2 in the open",
        Rule.OVERLAP,
        "The 1 and the 2 share two cells, which hold at most one mine (the "
        "1 allows no more). The 2 needs two, so its own cell on the right is "
        "a mine. Then the shared cells hold the 1's mine, and the 1's other "
        "cells are safe.",
        ("* . * . *", "s * . m .", "s 1 2 1 1"),
    ),
    parse(
        "1-2-1 in the open",
        Rule.OVERLAP,
        "The 2 shares two cells with each 1, and each pair holds at most "
        "one mine. So the 2 has a mine on each side beyond the shared "
        "pair: the cells above the 1s. Everything else the 1s see is safe.",
        ("* . * . *", "s m s m s", "s 1 2 1 s"),
    ),
    parse(
        "1-2-2-1 in the open",
        Rule.OVERLAP,
        "Each 2 shares two cells with the 1 beside it, holding at most one "
        "mine, so its cell beyond them is a mine: the two middle cells. "
        "The 1s are then satisfied, and their other cells are safe.",
        ("* . * . * .", "s s m m s s", "s 1 2 2 1 s"),
    ),
    parse(
        "The 1-3-1 squeeze",
        Rule.REGION,
        "The 3 needs three mines among five cells. Each 1 allows at most one "
        "mine on its side, so the 3 must use the cell in the middle and one "
        "mine on each side. Then each 1 has its mine beside the 3, and the "
        "cells at the walls are safe. No two numbers show this alone; it "
        "takes all three.",
        ("* * . . *", "s . m . s", "1 * 3 * 1"),
    ),
    parse(
        "The last mine",
        Rule.GLOBAL,
        "One mine is left on the board, and the 1s need it in one of their "
        "two cells. So every hidden cell away from the 1s is safe.",
        ("s * 1 0", "s . 1 0"),
    ),
    parse(
        "Every cell a mine",
        Rule.GLOBAL,
        "Three mines are left. The 1s take one of them, so the other two "
        "must be in the two hidden cells away from the 1s.",
        ("m * 1 0", "m . 1 0"),
    ),
)


def patterns_for(rule: Rule) -> tuple[Pattern, ...]:
    """List the patterns of one rule.

    Args:
        rule: The rule.

    Returns:
        Its patterns, in library order.
    """
    return tuple(pattern for pattern in PATTERNS if pattern.rule is rule)
