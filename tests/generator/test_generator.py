from __future__ import annotations

import os

import pytest

from board import OpeningPolicy
from generator import (
    PRESETS,
    Difficulty,
    GenerationFailed,
    GenerationRequest,
    Generator,
    Level,
)
from proof import ProofChecker
from solver import Oracle, Solver, Tier

SEEDS = int(os.environ.get("GENERATOR_SEEDS", "15"))
R3_LEVELS = (Level.BEGINNER, Level.INTERMEDIATE, Level.ADVANCED)


def _request(level: Level, seed: int, corner: bool = False) -> GenerationRequest:
    preset = PRESETS[level]
    click = 0 if corner else (preset.height // 2) * preset.width + preset.width // 2
    return GenerationRequest(
        preset.width, preset.height, preset.mines, click, preset.difficulty, seed=seed
    )


@pytest.mark.parametrize("level", R3_LEVELS)
def test_generator_properties(level: Level) -> None:
    generator = Generator()
    for seed in range(SEEDS):
        request = _request(level, seed, corner=seed % 3 == 0)
        result = generator.generate(request)
        board = result.board
        assert board.mine_count == request.mines
        assert board.clue(request.first_click) == 0
        assert not board.is_mine(request.first_click)
        ProofChecker().check(board, result.proof, request.policy)
        assert (
            max(step.tier for step in result.proof.steps) <= request.difficulty.max_tier
        )
        assert request.difficulty.floor_met(result.proof.steps)
        # The ceiling solver alone solves the published board.
        oracle = Oracle(board)
        replay = Solver(request.difficulty.max_tier).solve(
            oracle.start(request.first_click), oracle
        )
        assert replay.solved


def test_generation_is_deterministic() -> None:
    first = Generator().generate(_request(Level.INTERMEDIATE, 7))
    second = Generator().generate(_request(Level.INTERMEDIATE, 7))
    assert first.board == second.board
    assert first.proof == second.proof
    assert first.stats.repairs == second.stats.repairs
    other = Generator().generate(_request(Level.INTERMEDIATE, 8))
    assert other.board != first.board


def test_safe_cell_policy() -> None:
    request = GenerationRequest(
        8, 8, 10, 0, Difficulty(Tier.T1), policy=OpeningPolicy.SAFE_CELL, seed=3
    )
    result = Generator().generate(request)
    assert not result.board.is_mine(0)
    ProofChecker().check(result.board, result.proof, OpeningPolicy.SAFE_CELL)
    assert result.stats.elapsed_ms > 0
    assert result.stats.solves >= 1


def test_request_validation() -> None:
    with pytest.raises(ValueError, match="off the board"):
        GenerationRequest(3, 3, 1, 9, Difficulty(Tier.T0))
    with pytest.raises(ValueError, match="fit"):
        GenerationRequest(3, 3, 1, 4, Difficulty(Tier.T0))
    with pytest.raises(ValueError, match="fit"):
        GenerationRequest(3, 3, -1, 0, Difficulty(Tier.T0))


def test_unsolvable_requests_fail_within_budget() -> None:
    # 2x2, one mine, first click in a corner: always a three-way guess.
    coin = GenerationRequest(
        2, 2, 1, 3, Difficulty(Tier.T1), policy=OpeningPolicy.SAFE_CELL
    )
    with pytest.raises(GenerationFailed):
        Generator(max_reseeds=2).generate(coin)
    # No mines can never contain a T1 step.
    empty = GenerationRequest(4, 4, 0, 0, Difficulty(Tier.T1, min_top_steps=1))
    with pytest.raises(GenerationFailed):
        Generator(max_reseeds=0).generate(empty)
    # A full board has no safe cell to swap a mine into.
    full = GenerationRequest(
        3, 1, 2, 0, Difficulty(Tier.T0, min_top_steps=5), policy=OpeningPolicy.SAFE_CELL
    )
    with pytest.raises(GenerationFailed):
        Generator(max_reseeds=0).generate(full)


def test_difficulty_deficit() -> None:
    hard = Difficulty(Tier.T1, min_top_steps=2, min_overlap=1)
    assert hard.deficit(()) == 3
    assert not hard.floor_met(())
    assert Difficulty(Tier.T0).floor_met(())


def test_resume_round_selection() -> None:
    from generator.generate import _resume_round
    from tests.fixtures import ONE_TWO_ONE, ONE_TWO_ONE_CLICK

    oracle = Oracle(ONE_TWO_ONE)
    result = Solver().solve(oracle.start(ONE_TWO_ONE_CLICK), oracle)
    # Every cell neighbours the first opening: nothing can be reused.
    assert _resume_round(result, ONE_TWO_ONE.grid, (1, 1)) is None
    stuck = Solver(Tier.T0).solve(oracle.start(ONE_TWO_ONE_CLICK), oracle)
    assert stuck.rounds == ()
    assert _resume_round(stuck, ONE_TWO_ONE.grid, (1, 1)) is None


def test_resumed_solves_equal_fresh_solves() -> None:
    import random

    from board import Board
    from generator.generate import _resume_round

    rng = random.Random(5)
    generated = Generator().generate(_request(Level.INTERMEDIATE, 3))
    board, click = generated.board, generated.request.first_click
    solver = Solver(Tier.T1)
    base = solver.solve(Oracle(board).start(click), Oracle(board))
    movable = [c for c in board.grid.cells() if c not in base.rounds[0][0].revealed]
    resumed_some = False
    for _ in range(60):
        a = rng.choice(sorted(board.mines))
        b = rng.choice([c for c in movable if not board.is_mine(c)])
        swapped = Board(board.grid, board.mines ^ {a, b})
        oracle = Oracle(swapped)
        fresh = solver.solve(oracle.start(click), oracle)
        index = _resume_round(base, board.grid, (a, b))
        if index is None:
            continue
        resumed_some = True
        resumed = solver.resume(base, index, oracle)
        assert resumed.steps == fresh.steps
        assert resumed.status == fresh.status
        assert resumed.available == fresh.available
    assert resumed_some


@pytest.mark.parametrize("level", (Level.EXPERT, Level.MASTER))
def test_expert_and_master_generation(level: Level) -> None:
    for seed in range(max(2, SEEDS // 5)):
        request = _request(level, seed)
        result = Generator().generate(request)
        ProofChecker().check(result.board, result.proof, request.policy)
        assert request.difficulty.floor_met(result.proof.steps)
        assert max(s.tier for s in result.proof.steps) == request.difficulty.max_tier
