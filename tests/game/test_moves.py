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
