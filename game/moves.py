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


@dataclass(frozen=True, slots=True)
class Move:
    """One action that opened cells.

    Flags are not moves: the solver ignores them. ``targets`` are the
    cells the action asked to open (a click, a chord's unflagged
    neighbours, an auto step's safe cells). ``opened`` are the cells it
    actually opened, cascades included, so a replay never has to guess
    which flags were set at the time.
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
    return Move(MoveKind(kind), cell, tuple(targets), tuple(opened), exploded)
