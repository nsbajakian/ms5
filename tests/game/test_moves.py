from __future__ import annotations

from typing import Any

import pytest

from game import Move, MoveKind
from game.moves import move_from_json, move_to_json


def test_round_trip() -> None:
    move = Move(MoveKind.CHORD, 4, (1, 7), (1,), exploded=7)
    assert move_from_json(move_to_json(move), 9) == move
    plain = Move(MoveKind.REVEAL, 3, (3,), (3, 4, 5))
    assert move_to_json(plain) == ["reveal", 3, [3], [3, 4, 5], None, 0.0]
    assert move_from_json(move_to_json(plain), 9) == plain
    flag = Move(MoveKind.FLAG, 2, (2,), (), None, 12)
    assert move_from_json(move_to_json(flag), 9).at == 12.0


@pytest.mark.parametrize(
    "data",
    [
        "not a list",
        ["reveal", 0, [0], [0], None],
        ["reveal", 0, [0], [0], None, -1.0],
        ["reveal", 0, [0], [0], None, "soon"],
        ["reveal", 0, [0], [0], None, True],
        ["jump", 0, [0], [0], None, 0.0],
        ["reveal", 9, [0], [0], None, 0.0],
        ["reveal", 0, [0], [-1], None, 0.0],
        ["reveal", 0, [0], [0], 9, 0.0],
        ["reveal", True, [0], [0], None, 0.0],
        ["reveal", 0, [], [0], None, 0.0],
        ["reveal", 0, [0], [], 1, 0.0],
        ["flag", 0, [0, 1], [], None, 0.0],
        ["flag", 0, [0], [3], None, 0.0],
        ["unflag", 0, [0], [], 0, 0.0],
    ],
)
def test_malformed_moves_are_rejected(data: Any) -> None:
    with pytest.raises(ValueError):
        move_from_json(data, 9)


def test_marked_cells_fold() -> None:
    from game.moves import marked_cells

    moves = [
        Move(MoveKind.MARK, 1, (1,), ()),
        Move(MoveKind.MARK, 2, (2,), ()),
        Move(MoveKind.UNMARK, 2, (2,), ()),
        Move(MoveKind.MARK, 3, (3,), ()),
        Move(MoveKind.REVEAL, 3, (3,), (3, 4)),
    ]
    assert marked_cells(moves) == {1}


def test_mark_moves_round_trip_and_open_nothing() -> None:
    mark = Move(MoveKind.MARK, 2, (2,), (), None, 3.0)
    assert move_from_json(move_to_json(mark), 9) == mark
    with pytest.raises(ValueError):
        move_from_json(["mark", 0, [0], [3], None, 0.0], 9)


def test_noted_cells_fold() -> None:
    from game.moves import noted_cells

    moves = [
        Move(MoveKind.NOTE, 1, (1,), ()),
        Move(MoveKind.NOTE, 2, (2,), ()),
        Move(MoveKind.UNNOTE, 2, (2,), ()),
        Move(MoveKind.NOTE, 3, (3,), ()),
        Move(MoveKind.MARK, 4, (4,), ()),
        Move(MoveKind.REVEAL, 3, (3,), (3, 5)),
    ]
    assert noted_cells(moves) == {1}
