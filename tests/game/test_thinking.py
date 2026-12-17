from __future__ import annotations

from game import Move, MoveKind
from game.thinking import BUCKETS, Heat, heat, pauses


def reveal(cell: int, opened: tuple[int, ...], at: float) -> Move:
    return Move(MoveKind.REVEAL, cell, (cell,), opened, None, at)


def test_a_cell_gets_the_pause_before_its_move() -> None:
    moves = (
        reveal(0, (0, 1), 0.0),
        Move(MoveKind.FLAG, 5, (5,), (), None, 1.5),
        reveal(2, (2,), 4.0),
        reveal(3, (3, 4), 4.5),
    )
    assert pauses(moves) == {2: 2.5, 3: 0.5, 4: 0.5}


def test_an_undone_move_leaves_no_pause() -> None:
    lost = Move(MoveKind.REVEAL, 2, (2,), (), 2, 9.0)
    moves = (
        reveal(0, (0, 1), 0.0),
        reveal(3, (3,), 2.0),
        Move(MoveKind.UNDO, 3, (3,), (), None, 3.0),
        lost,
    )
    assert pauses(moves) == {}
    undone = (*moves[:3], reveal(3, (3,), 7.0))
    assert pauses(undone) == {3: 4.0}


def test_levels_run_from_quick_to_slow() -> None:
    result = heat({0: 0.0, 1: 0.5, 2: 4.5, 3: 16.5, 4: 25.0})
    assert result.levels == {0: 0, 1: 0, 2: 2, 3: 4, 4: 4}
    assert result.edges[0] == 0.0 and result.edges[-1] == 25.0
    assert len(result.legend) == BUCKETS
    assert result.legend[0] == "0.0-1.0 s" and result.legend[-1] == "16.0-25.0 s"


def test_no_pauses_or_equal_pauses_are_all_level_zero() -> None:
    assert heat({}) == Heat({}, (0.0,) * (BUCKETS + 1))
    assert heat({3: 0.0, 4: 0.0}).levels == {3: 0, 4: 0}
