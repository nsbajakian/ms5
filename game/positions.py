"""Positions: a board with some cells open, as a puzzle shows it.

A position is what a player saw at one moment: the board and the cells
that were open. Flags are left out, because the solver ignores them (a
player's flags may be wrong). A position comes from a recorded game,
before one of its moves, or from a generated board, after some steps of
its proof. ``deductions`` says what the open cells prove.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from board import Board, Grid
from generator import GeneratedBoard
from solver import KnowledgeState, Oracle, ProofStep, Solver

from .moves import Move, opened_cells


@dataclass(frozen=True, slots=True)
class Position:
    """A board and the cells open on it."""

    board: Board
    opened: frozenset[int]

    def __post_init__(self) -> None:
        """Check that only safe cells on the board are open.

        Raises:
            ValueError: An open cell is off the board or holds a mine.
        """
        size = self.board.grid.size
        if any(not 0 <= cell < size for cell in self.opened):
            raise ValueError("An open cell is off the board")
        if self.opened & self.board.mines:
            raise ValueError("A mine cannot be open")

    @property
    def grid(self) -> Grid:
        """Return the board geometry.

        Returns:
            Grid.
        """
        return self.board.grid

    @property
    def revealed(self) -> Mapping[int, int]:
        """Return the clue of each open cell.

        Returns:
            Read-only mapping from cell to clue.
        """
        board = self.board
        return MappingProxyType({cell: board.clue(cell) for cell in self.opened})

    @property
    def hidden(self) -> frozenset[int]:
        """Return the cells that are not open.

        Returns:
            Hidden cells, mines included.
        """
        return frozenset(self.grid.cells()) - self.opened

    def state(self) -> KnowledgeState:
        """Return what the open cells tell, and nothing more.

        Returns:
            Knowledge with the open cells' clues and the mine total.
        """
        return KnowledgeState(self.grid, self.board.mine_count, self.revealed)

    def key(self) -> str:
        """Name the position, the same way every time.

        Returns:
            A short digest of the board and the open cells.
        """
        text = json.dumps(self.to_json(), sort_keys=True)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    def to_json(self) -> dict[str, Any]:
        """Encode the position.

        Returns:
            ``width``, ``height``, ``mines`` and ``opened`` (sorted cells),
            and ``hex`` for a hex board.
        """
        data: dict[str, Any] = {
            "width": self.grid.width,
            "height": self.grid.height,
            "mines": sorted(self.board.mines),
            "opened": sorted(self.opened),
        }
        if self.grid.hex:
            data["hex"] = True
        return data

    @classmethod
    def from_json(cls, data: Any) -> Position:
        """Decode and validate a position written by ``to_json``.

        Args:
            data: Decoded JSON value.

        Returns:
            The position.

        Raises:
            ValueError: The value is malformed or does not fit the board.
        """
        if not isinstance(data, dict) or set(data) - {"hex"} != {
            "width",
            "height",
            "mines",
            "opened",
        }:
            raise ValueError("A position needs width, height, mines and opened")
        width, height = data["width"], data["height"]
        cells = [data["mines"], data["opened"]]
        if type(width) is not int or type(height) is not int:
            raise ValueError("A position's size must be whole numbers")
        if not all(
            isinstance(c, list) and all(type(i) is int for i in c) for c in cells
        ):
            raise ValueError("A position's cells must be lists of cell numbers")
        hex_board = data.get("hex", False)
        if type(hex_board) is not bool:
            raise ValueError("A position's hex must be true or false")
        board = Board(Grid(width, height, hex_board), frozenset(data["mines"]))
        return cls(board, frozenset(data["opened"]))


@dataclass(frozen=True, slots=True)
class Deductions:
    """What a position proves, and the solver steps that prove it.

    ``safe`` and ``mines`` are the hidden cells the steps decide. The
    steps are found without opening anything, so a cell is listed only
    when the open cells alone prove it.
    """

    safe: frozenset[int]
    mines: frozenset[int]
    steps: tuple[ProofStep, ...]

    def step_for(self, cell: int) -> ProofStep | None:
        """Find the first step that decides a cell.

        Args:
            cell: A cell.

        Returns:
            The step, or None when no step decides it.
        """
        return next((s for s in self.steps if cell in s.conclusions), None)


def deductions(position: Position, solver: Solver) -> Deductions:
    """Work out what a position's open cells prove.

    Args:
        position: The position.
        solver: Solver to use; its tier ceiling limits the reasoning.

    Returns:
        The cells proven safe or mines, with the steps.
    """
    steps = solver.solve(position.state()).steps
    safe: frozenset[int] = frozenset().union(*(s.safe for s in steps))
    mines: frozenset[int] = frozenset().union(*(s.mines for s in steps))
    return Deductions(safe, mines, steps)


def position_before(board: Board, moves: Sequence[Move], index: int) -> Position:
    """Return what a recorded game showed just before one of its moves.

    Args:
        board: The game's board.
        moves: Its moves, oldest first.
        index: The move; ``len(moves)`` gives the final position.

    Returns:
        The open cells before that move, with undos applied.
    """
    return Position(board, frozenset(opened_cells(moves[:index])))


def position_at_step(generated: GeneratedBoard, step: int) -> Position:
    """Return a generated board after the first click and some proof steps.

    Args:
        generated: A board with its proof.
        step: Steps already played, from 0 (only the first click) to the
            proof's length.

    Returns:
        The open cells at that point.

    Raises:
        ValueError: ``step`` is outside the proof.
    """
    steps = generated.proof.steps
    if not 0 <= step <= len(steps):
        raise ValueError("The step is outside the proof")
    first = Oracle(generated.board).start(generated.proof.first_click)
    opened = set(first.revealed)
    for item in steps[:step]:
        opened |= item.revealed
    return Position(generated.board, frozenset(opened))
