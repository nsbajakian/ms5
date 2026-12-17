"""The record of a game's moves, kept so a finished game can be replayed."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class MoveKind(StrEnum):
    """How a move was made."""

    REVEAL = "reveal"
    CHORD = "chord"
    AUTO = "auto"
    FLAG = "flag"
    UNFLAG = "unflag"
    MARK = "mark"
    UNMARK = "unmark"
    NOTE = "note"
    UNNOTE = "unnote"
    UNDO = "undo"


FLAG_KINDS = frozenset({MoveKind.FLAG, MoveKind.UNFLAG})
# Safe marks and notes: the player's own markings, which open nothing.
MARK_KINDS = frozenset({MoveKind.MARK, MoveKind.UNMARK, MoveKind.NOTE, MoveKind.UNNOTE})
NON_OPENING_KINDS = FLAG_KINDS | MARK_KINDS | {MoveKind.UNDO}


def without_marks(moves: Iterable[Move]) -> tuple[Move, ...]:
    """Drop the safe marks and notes from a game's moves.

    Marks and notes are a scratchpad for working out a position: the
    game keeps them (a save restores them), but replay and its analysis
    leave them out.

    Args:
        moves: Moves, oldest first.

    Returns:
        The other moves, in order.
    """
    return tuple(move for move in moves if move.kind not in MARK_KINDS)


@dataclass(frozen=True, slots=True)
class Move:
    """One action: opening cells, placing or removing a flag or a safe mark, or an undo.

    The solver ignores flags and marks, but a replay judges them as
    assumptions.
    For an opening action, ``targets`` are the cells it asked to open (a
    click, a chord's unflagged neighbors, an auto step's safe cells) and
    ``opened`` the cells it actually opened, cascades included. A flag
    or mark action has its cell as the only target and opens nothing.
    An undo takes back the losing move just before it: its only target is
    the mine that move hit, and it opens nothing.

    ``at`` is when the move was made, in seconds on the game clock
    (``Game.elapsed``): 0 for the first click, and a move before the first
    click is at 0. The clock excludes time after a loss that was undone.
    """

    kind: MoveKind
    cell: int
    targets: tuple[int, ...]
    opened: tuple[int, ...]
    exploded: int | None = None
    at: float = 0.0


def opened_cells(moves: Sequence[Move]) -> list[int]:
    """List the cells open after some moves, with undos applied.

    Args:
        moves: Moves in order; each undo must follow the move it takes
            back.

    Returns:
        Opened cells, in the order they were opened.
    """
    opened: list[int] = []
    for index, move in enumerate(moves):
        if move.kind is MoveKind.UNDO:
            del opened[len(opened) - len(moves[index - 1].opened) :]
        else:
            opened.extend(move.opened)
    return opened


def marked_cells(moves: Sequence[Move]) -> frozenset[int]:
    """List the cells that carry a safe mark after some moves.

    A mark ends with an unmark and when its cell is opened. Placing a
    flag on a marked cell records an unmark first, so flags need no
    handling here.

    Args:
        moves: Moves in order.

    Returns:
        The marked cells.
    """
    return _held(moves, MoveKind.MARK, MoveKind.UNMARK)


def noted_cells(moves: Sequence[Move]) -> frozenset[int]:
    """List the cells that carry a note after some moves.

    A note ends like a mark: with an unnote, or when its cell is opened.

    Args:
        moves: Moves in order.

    Returns:
        The noted cells.
    """
    return _held(moves, MoveKind.NOTE, MoveKind.UNNOTE)


def _held(moves: Sequence[Move], on: MoveKind, off: MoveKind) -> frozenset[int]:
    cells: set[int] = set()
    for move in moves:
        if move.kind is on:
            cells.add(move.cell)
        elif move.kind is off:
            cells.discard(move.cell)
        else:
            cells.difference_update(move.opened)
    return frozenset(cells)


def move_to_json(move: Move) -> list[Any]:
    """Encode a move as a compact JSON array.

    Args:
        move: Move to encode.

    Returns:
        ``[kind, cell, targets, opened, exploded, at]``.
    """
    return [
        move.kind.value,
        move.cell,
        list(move.targets),
        list(move.opened),
        move.exploded,
        move.at,
    ]


def move_from_json(data: Any, size: int) -> Move:
    """Decode and validate a move written by ``move_to_json``.

    Args:
        data: Decoded JSON value.
        size: Number of cells on the board.

    Returns:
        The move.

    Raises:
        ValueError: The value is malformed or names a cell outside the
            board.
    """
    if not isinstance(data, list) or len(data) != 6:
        raise ValueError("A saved move must be a list of six items")
    kind, cell, targets, opened, exploded, at = data
    cells = [cell, *targets, *opened] + ([] if exploded is None else [exploded])
    if any(type(c) is not int or not 0 <= c < size for c in cells):
        raise ValueError("A saved move names a cell outside the board")
    if not targets or (exploded is not None and exploded not in targets):
        raise ValueError("A saved move has inconsistent targets")
    if type(at) not in (int, float) or at < 0:
        raise ValueError("A saved move has an invalid time")
    move = Move(
        MoveKind(kind), cell, tuple(targets), tuple(opened), exploded, float(at)
    )
    if move.kind in NON_OPENING_KINDS and (
        len(targets) != 1 or opened or exploded is not None
    ):
        raise ValueError(
            "A saved flag, mark or undo must target one cell and open none"
        )
    return move
