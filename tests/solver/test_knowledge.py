from __future__ import annotations

import pytest
from hypothesis import given

from board import Board, Grid
from solver import (
    Constraint,
    ContradictionError,
    KnowledgeState,
    MineRevealedError,
    Oracle,
    Source,
    SourceKind,
)
from tests.strategies import boards


def test_constraint_validation_and_reduce() -> None:
    c = Constraint(frozenset({1, 2, 3}), 2, Source.clue(0))
    assert c.size == 3
    assert c.key == (frozenset({1, 2, 3}), 2)
    reduced = c.reduce(known_safe={1}, known_mines={2})
    assert reduced == Constraint(frozenset({3}), 1, Source.clue(0))
    with pytest.raises(ContradictionError):
        c.reduce(known_safe={1, 2}, known_mines=())
    with pytest.raises(ContradictionError):
        Constraint(frozenset({1}), -1, Source.clue(0))
    with pytest.raises(ContradictionError):
        Constraint(frozenset({1}), 2, Source.clue(0))


def test_constraint_is_satisfied() -> None:
    c = Constraint(frozenset({1, 2}), 1, Source.global_count())
    assert c.source.kind is SourceKind.GLOBAL
    assert c.is_satisfied({1: True, 2: False})
    assert not c.is_satisfied({1: True, 2: True})


def test_state_validation() -> None:
    grid = Grid(3, 3)
    with pytest.raises(ValueError):
        KnowledgeState(grid, 10)
    with pytest.raises(ValueError):
        KnowledgeState(grid, 1, {9: 0})
    with pytest.raises(ValueError):
        KnowledgeState(grid, 1, {0: 4})
    with pytest.raises(ValueError):
        KnowledgeState(grid, 1, mines=frozenset({9}))
    with pytest.raises(ContradictionError):
        KnowledgeState(grid, 1, {0: 1}, mines=frozenset({0}))
    with pytest.raises(ContradictionError):
        KnowledgeState(grid, 1, mines=frozenset({0}), safe=frozenset({0}))
    with pytest.raises(ContradictionError):
        KnowledgeState(grid, 1, mines=frozenset({0, 1}))


def test_state_updates_and_queries() -> None:
    grid = Grid(3, 1)
    state = KnowledgeState(grid, 1)
    assert state.unknown == {0, 1, 2}
    assert state.frontier() == frozenset()
    state = state.with_safe([2])
    assert state.safe == {2}
    state = state.with_revealed({0: 1, 2: 1})
    assert state.safe == frozenset()
    assert state.with_safe([0]).safe == frozenset()
    assert state.known_safe == {0, 2}
    assert state.frontier() == {1}
    assert state.remaining_mines == 1
    assert not state.is_solved
    solved = state.with_mines([1])
    assert solved.is_solved
    assert solved.remaining_mines == 0
    assert solved.clue_constraints() == ()


def test_revealed_is_immutable() -> None:
    clues = {0: 1}
    state = KnowledgeState(Grid(2, 1), 1, clues)
    clues[1] = 1
    assert dict(state.revealed) == {0: 1}
    with pytest.raises(TypeError):
        state.revealed[1] = 1  # type: ignore[index]


def test_clue_constraints_merge_duplicates_and_reduce() -> None:
    # Row: [r0=1][u1][r2=1] -- both clues give {1} = 1.
    grid = Grid(3, 1)
    state = KnowledgeState(grid, 1, {0: 1, 2: 1})
    assert state.clue_constraints() == (Constraint(frozenset({1}), 1, Source.clue(0)),)
    assert state.global_constraint() == Constraint(
        frozenset({1}), 1, Source.global_count()
    )


def test_clue_constraints_subtract_known_mines() -> None:
    grid = Grid(3, 1)
    state = KnowledgeState(grid, 2, {1: 2}, mines=frozenset({0}))
    assert state.clue_constraints() == (Constraint(frozenset({2}), 1, Source.clue(1)),)


def test_clue_constraints_detect_contradictions() -> None:
    grid = Grid(2, 1)
    with pytest.raises(ContradictionError):
        KnowledgeState(grid, 1, {0: 1}, safe=frozenset({1})).clue_constraints()
    with pytest.raises(ContradictionError):
        KnowledgeState(grid, 1, {0: 0}, mines=frozenset({1})).clue_constraints()


def _naive_flood(board: Board, start: int) -> set[int]:
    seen = {start}
    frontier = [start]
    while frontier:
        cell = frontier.pop()
        if board.clue(cell) == 0:
            for n in board.grid.neighbors(cell):
                if n not in seen:
                    seen.add(n)
                    frontier.append(n)
    return seen


@given(boards())
def test_oracle_cascade_matches_naive_flood(board: Board) -> None:
    safe = [c for c in board.grid.cells() if not board.is_mine(c)]
    if not safe:
        return
    oracle = Oracle(board)
    state = oracle.start(safe[0])
    assert set(state.revealed) == _naive_flood(board, safe[0])
    assert all(state.revealed[c] == board.clue(c) for c in state.revealed)
    assert oracle.board is board


def test_oracle_refuses_mines_and_skips_opened() -> None:
    board = Board(Grid(3, 1), frozenset({2}))
    oracle = Oracle(board)
    state = oracle.start(0)
    assert dict(state.revealed) == {0: 0, 1: 1}
    assert oracle.reveal(state, [1]).revealed == state.revealed
    with pytest.raises(MineRevealedError):
        oracle.reveal(state, [2])


def test_updates_validate_changed_cells() -> None:
    state = KnowledgeState(Grid(3, 1), 1, {0: 1}, mines=frozenset({1}))
    with pytest.raises(ValueError, match="range"):
        state.with_safe([5])
    with pytest.raises(ValueError, match="impossible"):
        state.with_revealed({2: 3})
    with pytest.raises(ContradictionError):
        state.with_revealed({1: 1})
    with pytest.raises(ContradictionError):
        state.with_mines([0])
    with pytest.raises(ContradictionError):
        state.with_mines([2])
    with pytest.raises(ContradictionError):
        state.with_safe([1])
    with pytest.raises(ContradictionError):
        KnowledgeState(Grid(3, 1), 2, safe=frozenset({2})).with_mines([2])


def test_states_refuse_assignment_and_deletion() -> None:
    state = KnowledgeState(Grid(3, 1), 1, {0: 1})
    with pytest.raises(AttributeError, match="immutable"):
        state.total_mines = 2
    with pytest.raises(AttributeError, match="immutable"):
        del state.mines
    assert repr(state) == ("KnowledgeState(3x1, opened=1, mines=0, safe=0, unknown=2)")


def test_scan_and_narrowed() -> None:
    # Row: [0=1][1 mine][2=1][3 unknown]; cell 0 settles once 1 is a mine.
    state = KnowledgeState(Grid(4, 1), 2, {0: 1, 2: 1})
    constraints, active = state.scan()
    assert constraints == state.clue_constraints()
    assert active == {0, 2}
    decided = state.with_mines([1])
    constraints, active = decided.scan()
    assert active == {2}
    narrowed = decided.narrowed(active)
    assert narrowed.clue_constraints() == decided.clue_constraints() == constraints
    assert narrowed.unknown == decided.unknown == {3}
    # Newly opened cells become active again after narrowing.
    opened = narrowed.with_revealed({3: 0})
    assert opened.scan()[1] == frozenset()
    assert opened.is_solved
