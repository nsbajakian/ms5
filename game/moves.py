"""The record of a game's moves, kept so a finished game can be replayed."""

from __future__ import annotations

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


FLAG_KINDS = frozenset({MoveKind.FLAG, MoveKind.UNFLAG})


@dataclass(frozen=True, slots=True)
class Move:
    """One action: opening cells, or placing or removing a flag.

    The solver ignores flags, but a replay judges them as assumptions.
    For an opening action, ``targets`` are the cells it asked to open (a
    click, a chord's unflagged neighbours, an auto step's safe cells) and
    ``opened`` the cells it actually opened, cascades included. A flag
    action has the flagged cell as its only target and opens nothing.
    """

    kind: MoveKind
    cell: int
    targets: tuple[int, ...]
    opened: tuple[int, ...]
    exploded: int | None = None


def move_to_json(move: Move) -> list[Any]:
    """Encode a move as a compact JSON array.

    Args:
        move: Move to encode.

    Returns:
        ``[kind, cell, targets, opened, exploded]``.
    """
    return [
        move.kind.value,
        move.cell,
        list(move.targets),
        list(move.opened),
        move.exploded,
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
    if not isinstance(data, list) or len(data) != 5:
        raise ValueError("A saved move must be a list of five items")
    kind, cell, targets, opened, exploded = data
    cells = [cell, *targets, *opened] + ([] if exploded is None else [exploded])
    if any(type(c) is not int or not 0 <= c < size for c in cells):
        raise ValueError("A saved move names a cell outside the board")
    if not targets or (exploded is not None and exploded not in targets):
        raise ValueError("A saved move has inconsistent targets")
    move = Move(MoveKind(kind), cell, tuple(targets), tuple(opened), exploded)
    if move.kind in FLAG_KINDS and (
        len(targets) != 1 or opened or exploded is not None
    ):
        raise ValueError("A saved flag move must target one cell and open none")
    return move
