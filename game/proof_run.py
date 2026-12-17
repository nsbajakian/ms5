"""The proof's run beside the player's: pairing the two orders of play.

The published proof opens the safe cells in a fixed order. A replay can
show a second board that plays that order, kept level with the share of
safe cells the player had opened, and list the regions the player opened
much earlier or later than the proof did. Both orders are described as
*stages*: the cells one action opened, in order. Cells of one stage count
as opened together, so the order inside a cascade never matters.

Everything here is pure; the replay window only draws it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import chain
from types import MappingProxyType

from analysis import cell_name
from board import Board, Grid
from solver import Proof

from .moves import Move, MoveKind

Stages = tuple[tuple[int, ...], ...]
THRESHOLD = 0.25
LIMIT = 8


def proof_stages(board: Board, proof: Proof) -> Stages:
    """List the cells the proof opens, one stage for each of its openings.

    The first stage is what the first click opens. Each proof step then
    opens the safe cells it concludes, with the cascades they cause.

    Args:
        board: The board the proof belongs to.
        proof: Its published proof.

    Returns:
        The stages, in order, each with the cells it newly opened.
    """
    opened: set[int] = set()
    stages: list[tuple[int, ...]] = []

    def open_from(cells: Sequence[int]) -> None:
        stage: list[int] = []
        stack = list(reversed(cells))
        while stack:
            cell = stack.pop()
            if cell in opened:
                continue
            opened.add(cell)
            stage.append(cell)
            if board.clue(cell) == 0:
                stack.extend(reversed(board.grid.neighbors(cell)))
        if stage:
            stages.append(tuple(stage))

    open_from((proof.first_click,))
    for step in proof.steps:
        open_from(sorted(step.safe))
    return tuple(stages)


def player_stages(moves: Sequence[Move]) -> Stages:
    """List the cells the player opened, one stage for each move.

    Args:
        moves: The game's moves, oldest first; an undo takes back the
            stage of the move before it.

    Returns:
        The stages, in order; moves that opened nothing leave none.
    """
    stages: list[tuple[int, ...]] = []
    for index, move in enumerate(moves):
        if move.kind is MoveKind.UNDO:
            if moves[index - 1].opened:
                stages.pop()
        elif move.opened:
            stages.append(move.opened)
    return tuple(stages)


def ranks(stages: Stages, total: int) -> Mapping[int, float]:
    """Give each cell the share of safe cells open once its stage is done.

    Args:
        stages: Stages of one run.
        total: Number of safe cells on the board.

    Returns:
        Share in (0, 1] by cell.
    """
    result: dict[int, float] = {}
    count = 0
    for stage in stages:
        count += len(stage)
        for cell in stage:
            result[cell] = count / total
    return MappingProxyType(result)


def proof_cells_at(stages: Stages, count: int) -> tuple[int, ...]:
    """Pick the cells the proof has opened when the player has opened some.

    The second board is kept level with the player: it shows as many safe
    cells as the player has open, which is the same share of the board.

    Args:
        stages: Stages of the proof.
        count: Number of safe cells the player has open.

    Returns:
        The first ``count`` cells of the proof's order (all of them if
        there are fewer).
    """
    return tuple(chain.from_iterable(stages))[: max(count, 0)]


@dataclass(frozen=True, slots=True)
class OrderDifference:
    """A region the player opened much earlier or later than the proof.

    ``shift`` is the player's share of opened cells at that region minus
    the proof's, on average: positive when the player opened it later.
    """

    cells: tuple[int, ...]
    shift: float

    @property
    def later(self) -> bool:
        """Report whether the player opened the region after the proof.

        Returns:
            True when the shift is positive.
        """
        return self.shift > 0


def differences(
    grid: Grid,
    yours: Stages,
    proof: Stages,
    threshold: float = THRESHOLD,
    limit: int = LIMIT,
) -> tuple[OrderDifference, ...]:
    """Find where the two orders differ most.

    A cell differs when the share of safe cells open at its stage differs
    between the runs by at least ``threshold``. Neighboring cells that
    differ in the same direction form one region. Cells the player never
    opened (after a loss) are not compared.

    Args:
        grid: Board geometry.
        yours: The player's stages.
        proof: The proof's stages.
        threshold: Smallest difference in shares that counts.
        limit: Most regions to return.

    Returns:
        Regions, the biggest first (the one with the lowest cell first on
        a tie).
    """
    total = sum(len(stage) for stage in proof)
    mine, theirs = ranks(yours, total), ranks(proof, total)
    shift = {
        cell: mine[cell] - theirs[cell]
        for cell in mine
        if cell in theirs and abs(mine[cell] - theirs[cell]) >= threshold
    }
    regions: list[OrderDifference] = []
    seen: set[int] = set()
    for start in sorted(shift):
        if start in seen:
            continue
        seen.add(start)
        group, stack = [start], [start]
        while stack:
            for neighbor in grid.neighbors(stack.pop()):
                if (
                    neighbor in shift
                    and neighbor not in seen
                    and (shift[neighbor] > 0) == (shift[start] > 0)
                ):
                    seen.add(neighbor)
                    group.append(neighbor)
                    stack.append(neighbor)
        mean = sum(shift[c] for c in group) / len(group)
        regions.append(OrderDifference(tuple(sorted(group)), mean))
    regions.sort(key=lambda r: (-len(r.cells), r.cells[0]))
    return tuple(regions[:limit])


def describe_difference(item: OrderDifference, grid: Grid) -> str:
    """Write one region for the list beside the second board.

    Args:
        item: The region.
        grid: Board geometry, for cell names.

    Returns:
        For example ``"7 cells from (3, 4): opened 31% of the board
        later than the proof"``.
    """
    count = len(item.cells)
    noun = "cell" if count == 1 else "cells"
    when = "later" if item.later else "earlier"
    return (
        f"{count} {noun} from {cell_name(grid, item.cells[0])}: opened "
        f"{abs(item.shift):.0%} of the board {when} than the proof"
    )


class ProofBoard:
    """The proof's run as a board position, for drawing beside a replay.

    It has the read-only view of a game that the board canvas draws, and
    shows the first cells of the proof's order.
    """

    def __init__(self, board: Board, stages: Stages) -> None:
        """Start with nothing open.

        Args:
            board: The game's board.
            stages: Stages of the board's proof.
        """
        self._board = board
        self._stages = stages
        self._revealed: Mapping[int, int] = MappingProxyType({})

    def show(self, count: int) -> None:
        """Open the first cells of the proof's order.

        Args:
            count: How many safe cells to show open.
        """
        cells = proof_cells_at(self._stages, count)
        self._revealed = MappingProxyType({c: self._board.clue(c) for c in cells})

    @property
    def grid(self) -> Grid:
        """Return the board geometry.

        Returns:
            Grid.
        """
        return self._board.grid

    @property
    def board(self) -> Board:
        """Return the board.

        Returns:
            Board; its mines are never shown on this view.
        """
        return self._board

    @property
    def revealed(self) -> Mapping[int, int]:
        """Return the opened cells.

        Returns:
            Clue of each opened cell.
        """
        return self._revealed

    @property
    def flags(self) -> frozenset[int]:
        """Return the flags, of which there are none.

        Returns:
            An empty set.
        """
        return frozenset()

    @property
    def marks(self) -> frozenset[int]:
        """Return the safe marks, of which there are none.

        Returns:
            An empty set.
        """
        return frozenset()

    @property
    def notes(self) -> frozenset[int]:
        """Return the notes, of which there are none.

        Returns:
            An empty set.
        """
        return frozenset()

    @property
    def exploded(self) -> None:
        """Return the exploded mine, of which there is none.

        Returns:
            None.
        """
        return None

    @property
    def finished(self) -> bool:
        """Report whether mines are shown, which they never are.

        Returns:
            False.
        """
        return False
