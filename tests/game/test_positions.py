"""Positions: building them, what they prove, and their JSON form."""

from __future__ import annotations

from typing import Any

import pytest

from board import Board, Grid
from game.positions import (
    Position,
    deductions,
    position_at_step,
    position_before,
)
from generator import Difficulty, GenerationRequest, Generator
from solver import Oracle, Solver, Tier
from tests.fixtures import ONE_TWO_ONE, ONE_TWO_ONE_CLICK
from tests.game.test_replay import play

# After the click on cell 7, rows 1 and 2 are open.
OPENED = frozenset({3, 4, 5, 6, 7, 8})


def test_a_position_shows_the_clues_of_its_open_cells() -> None:
    position = Position(ONE_TWO_ONE, OPENED)
    assert dict(position.revealed) == {3: 1, 4: 2, 5: 1, 6: 0, 7: 0, 8: 0}
    assert position.hidden == {0, 1, 2}
    assert position.grid == ONE_TWO_ONE.grid
    state = position.state()
    assert state.unknown == {0, 1, 2}
    assert state.total_mines == 2


@pytest.mark.parametrize("opened", [{9}, {-1}, {0}])
def test_only_safe_cells_on_the_board_can_be_open(opened: set[int]) -> None:
    with pytest.raises(ValueError):
        Position(ONE_TWO_ONE, frozenset(opened))


def test_the_key_names_board_and_open_cells() -> None:
    position = Position(ONE_TWO_ONE, OPENED)
    assert position.key() == Position(ONE_TWO_ONE, OPENED).key()
    assert position.key() != Position(ONE_TWO_ONE, OPENED - {3}).key()
    assert len(position.key()) == 16


def test_a_position_round_trips_through_json() -> None:
    position = Position(ONE_TWO_ONE, OPENED)
    assert position.to_json() == {
        "width": 3,
        "height": 3,
        "mines": [0, 2],
        "opened": [3, 4, 5, 6, 7, 8],
    }
    assert Position.from_json(position.to_json()) == position


def _json(**changes: Any) -> dict[str, Any]:
    data = Position(ONE_TWO_ONE, OPENED).to_json()
    data.update(changes)
    return data


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"width": 3},
        _json(extra=1),
        _json(width="3"),
        _json(height=3.0),
        _json(mines="0"),
        _json(opened=[3, "4"]),
        _json(mines=[9]),
        _json(opened=[0]),
        _json(width=0),
    ],
)
def test_malformed_positions_are_rejected(data: Any) -> None:
    with pytest.raises(ValueError):
        Position.from_json(data)


def test_deductions_use_only_the_open_cells() -> None:
    found = deductions(Position(ONE_TWO_ONE, OPENED), Solver())
    assert found.safe == {1}
    assert found.mines == {0, 2}
    step = found.step_for(1)
    assert step is not None and 1 in step.safe
    assert found.step_for(7) is None


def test_the_tier_ceiling_limits_deductions() -> None:
    found = deductions(Position(ONE_TWO_ONE, OPENED), Solver(max_tier=Tier.T0))
    assert found.safe == frozenset()
    assert found.mines == frozenset()
    assert found.steps == ()


def test_a_position_before_a_recorded_move() -> None:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    assert position_before(ONE_TWO_ONE, game.moves, 0).opened == frozenset()
    assert position_before(ONE_TWO_ONE, game.moves, 1).opened == OPENED
    assert position_before(ONE_TWO_ONE, game.moves, 2).opened == OPENED | {1}


def test_a_position_partway_through_a_proof() -> None:
    request = GenerationRequest(9, 9, 10, 40, Difficulty(Tier.T1), seed=3)
    generated = Generator().generate(request)
    steps = generated.proof.steps
    start = Oracle(generated.board).start(40)
    assert position_at_step(generated, 0).opened == start.revealed.keys()
    first = position_at_step(generated, 1).opened
    assert first == start.revealed.keys() | steps[0].revealed
    end = position_at_step(generated, len(steps)).opened
    assert end == frozenset(range(81)) - generated.board.mines
    for step in (-1, len(steps) + 1):
        with pytest.raises(ValueError):
            position_at_step(generated, step)


def test_a_position_may_have_nothing_open() -> None:
    position = Position(Board(Grid(2, 1), frozenset({0})), frozenset())
    assert position.hidden == {0, 1}
    assert dict(position.revealed) == {}
