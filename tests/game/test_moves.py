from __future__ import annotations

from typing import Any

import pytest

from game import Move, MoveKind
from game.moves import move_from_json, move_to_json


def test_round_trip() -> None:
    move = Move(MoveKind.CHORD, 4, (1, 7), (1,), exploded=7)
    assert move_from_json(move_to_json(move), 9) == move
    plain = Move(MoveKind.REVEAL, 3, (3,), (3, 4, 5))
    assert move_to_json(plain) == ["reveal", 3, [3], [3, 4, 5], None]
    assert move_from_json(move_to_json(plain), 9) == plain
    flag = Move(MoveKind.FLAG, 2, (2,), ())
    assert move_from_json(move_to_json(flag), 9) == flag


@pytest.mark.parametrize(
    "data",
    [
        "not a list",
        ["reveal", 0, [0], [0]],
        ["jump", 0, [0], [0], None],
        ["reveal", 9, [0], [0], None],
        ["reveal", 0, [0], [-1], None],
        ["reveal", 0, [0], [0], 9],
        ["reveal", True, [0], [0], None],
        ["reveal", 0, [], [0], None],
        ["reveal", 0, [0], [], 1],
        ["flag", 0, [0, 1], [], None],
        ["flag", 0, [0], [3], None],
        ["unflag", 0, [0], [], 0],
    ],
)
def test_malformed_moves_are_rejected(data: Any) -> None:
    with pytest.raises(ValueError):
        move_from_json(data, 9)
