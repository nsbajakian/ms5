from __future__ import annotations

from board import Board, build_clues


class BoardConstructionError(RuntimeError):
    """Raised when a board cannot be constructed from an assignment."""

    pass


def assignment_to_board(assignment: dict[int, bool], width: int, height: int) -> Board:
    """Convert an assignment into a board.

    Args:
        assignment: Mapping of variable IDs to mine values.
        width: Board width.
        height: Board height.

    Returns:
        Constructed board instance.

    Raises:
        BoardConstructionError: Assignment size does not match
            the requested board dimensions.
    """
    expected = width * height

    if len(assignment) != expected:
        raise BoardConstructionError("Assignment size does not match board dimensions")

    mines: set[tuple[int, int]] = set()

    for index, is_mine in assignment.items():
        if not is_mine:
            continue

        x = index % width
        y = index // width

        mines.add((x, y))

    clues = build_clues(width, height, mines)

    return Board(width=width, height=height, mines=frozenset(mines), clues=clues)
