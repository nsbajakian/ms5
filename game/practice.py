"""Practice assists that decide in ``game``: the hint ladder and risky clicks.

The hint ladder gives a deduction away in three steps. These helpers
build the partial descriptions and highlights of the first two, and
decide which opens the safety check should ask about.
"""

from __future__ import annotations

from dataclasses import replace
from enum import Enum

from analysis import Explanation, cell_name
from board import Grid
from solver import Solver

from .assists import AssistKind
from .game import Game, GameStatus


class HintLevel(Enum):
    """How much of the next deduction a hint gives away."""

    REGION = AssistKind.HINT_REGION
    RULE = AssistKind.HINT_RULE
    CELL = AssistKind.HINT_CELL

    @property
    def kind(self) -> AssistKind:
        """Return the assist a hint of this level marks the game with.

        Returns:
            Assist kind.
        """
        return self.value

    @property
    def next(self) -> HintLevel:
        """Return the level asked for by pressing Hint again.

        Returns:
            The next level; the last level stays.
        """
        order = list(HintLevel)
        return order[min(order.index(self) + 1, len(order) - 1)]


def describe_region(item: Explanation, grid: Grid) -> str:
    """Point at where the next deduction is, without naming its rule.

    Args:
        item: Explanation of the next deduction.
        grid: Board geometry.

    Returns:
        A sentence naming the columns and rows to look at.
    """
    cells = item.sources | item.premise_cells
    xs = [grid.coords(c)[0] + 1 for c in cells]
    ys = [grid.coords(c)[1] + 1 for c in cells]
    clues = len(item.sources)
    noun = "clue" if clues == 1 else "clues"
    return (
        f"Look at columns {min(xs)} to {max(xs)}, rows {min(ys)} to {max(ys)}: "
        f"there is a deduction using {clues} {noun} (outlined)."
    )


def describe_rule(item: Explanation, grid: Grid) -> str:
    """Name the deduction rule and its clues, without the conclusion.

    Args:
        item: Explanation of the next deduction.
        grid: Board geometry.

    Returns:
        A sentence naming the rule and the clue cells it uses.
    """
    names = ", ".join(cell_name(grid, c) for c in sorted(item.sources))
    where = f"the clues at {names}" if names else "the mine count of the whole board"
    return f"{item.rule.value} rule, using {where}."


def partial_highlight(item: Explanation) -> Explanation:
    """Keep the cells a deduction looks at and drop its conclusion.

    Args:
        item: Explanation of the next deduction.

    Returns:
        The explanation without its safe cells and mines.
    """
    return replace(item, safe=frozenset(), mines=frozenset())


def open_targets(game: Game, cell: int) -> frozenset[int]:
    """Find the cells that opening a cell would reveal.

    A reveal opens the cell itself; a chord opens the unflagged hidden
    neighbors of a number whose flags match its clue.

    Args:
        game: Game in progress.
        cell: Cell the player clicked.

    Returns:
        The cells opened; empty when the click does nothing.
    """
    if game.status is not GameStatus.PLAYING:
        return frozenset()
    revealed = game.revealed
    flags = game.flags
    if cell in revealed:
        neighbors = game.grid.neighbors(cell)
        if sum(1 for n in neighbors if n in flags) != revealed[cell]:
            return frozenset()
        return frozenset(n for n in neighbors if n not in flags and n not in revealed)
    if cell in flags:
        return frozenset()
    return frozenset((cell,))


def proven_safe(game: Game) -> frozenset[int]:
    """Find the hidden cells the player's view proves safe.

    Args:
        game: Game in progress.

    Returns:
        Cells that every deduction chain from the opened cells clears.
    """
    steps = Solver().solve(game.knowledge()).steps
    return frozenset().union(*(step.safe for step in steps))
