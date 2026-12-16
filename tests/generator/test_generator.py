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
from generator.generate import Backend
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


def test_difficulty_maxima() -> None:
    capped = Difficulty(Tier.T1, min_top_steps=1, max_top_steps=2, max_overlap=0)
    # Counts indexed by tier; the second argument is the Overlap count.
    assert capped.deficit_from_counts([5, 2, 0, 0], 0) == 0
    assert capped.deficit_from_counts([5, 4, 0, 0], 0) == 2
    assert capped.deficit_from_counts([5, 2, 0, 0], 3) == 3
    assert capped.deficit_from_counts([5, 0, 0, 0], 1) == 2
    # Intermediate stays below Advanced's floor on both counts.
    inter = PRESETS[Level.INTERMEDIATE].difficulty
    adv = PRESETS[Level.ADVANCED].difficulty
    assert inter.max_top_steps is not None and inter.max_overlap is not None
    assert inter.max_top_steps < adv.min_top_steps
    assert inter.max_overlap < adv.min_overlap


@pytest.mark.parametrize("level", (Level.EXPERT, Level.MASTER))
def test_expert_and_master_generation(level: Level) -> None:
    for seed in range(max(2, SEEDS // 5)):
        request = _request(level, seed)
        result = Generator().generate(request)
        ProofChecker().check(result.board, result.proof, request.policy)
        assert request.difficulty.floor_met(result.proof.steps)
        assert max(s.tier for s in result.proof.steps) == request.difficulty.max_tier


@pytest.mark.parametrize("backend", ["process", "thread"])
def test_parallel_generation_is_identical_to_sequential(backend: Backend) -> None:
    # Advanced seed 4 needs three reseeds, so with two workers the winning
    # attempt arrives in a later batch and earlier attempts must be skipped
    # in order; seed 1 succeeds on the first attempt while others run.
    requests = [_request(Level.ADVANCED, 4), _request(Level.ADVANCED, 1)]
    sequential = [Generator().generate(r) for r in requests]
    with Generator(workers=2, backend=backend) as parallel:
        assert parallel.workers == 2
        assert parallel.backend == backend
        parallel.start()
        results = [parallel.generate(r) for r in requests]
    assert results[0].stats.reseeds == 3
    for seq, par in zip(sequential, results, strict=True):
        assert par.board == seq.board
        assert par.proof == seq.proof
        assert (par.stats.repairs, par.stats.reseeds, par.stats.solves) == (
            seq.stats.repairs,
            seq.stats.reseeds,
            seq.stats.solves,
        )


def test_parallel_generation_failure_and_lifecycle() -> None:
    coin = GenerationRequest(
        2, 2, 1, 3, Difficulty(Tier.T1), policy=OpeningPolicy.SAFE_CELL
    )
    generator = Generator(workers=2, max_reseeds=3)
    with pytest.raises(GenerationFailed):
        generator.generate(coin)
    generator.close()
    generator.close()  # closing twice is harmless
    sequential = Generator()
    sequential.start()  # no pool to start
    sequential.close()
    with pytest.raises(ValueError, match="workers"):
        Generator(workers=0)
    with pytest.raises(ValueError, match="backend"):
        Generator(backend="fibers")  # type: ignore[arg-type]


def test_worker_warm_up_and_attempts_run_in_process() -> None:
    from generator.generate import SearchSettings, run_attempt, warm_worker

    warm_worker()
    request = _request(Level.BEGINNER, 2)
    first = run_attempt(request, 0, SearchSettings())
    assert first == run_attempt(request, 0, SearchSettings())
    assert first.mines is not None
    assert len(first.mines) == request.mines


def test_watch_parent_does_nothing_outside_a_child_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import multiprocessing
    import threading

    from generator.generate import init_process_worker

    monkeypatch.setattr(multiprocessing, "parent_process", lambda: None)
    before = threading.active_count()
    init_process_worker()
    assert threading.active_count() == before


def test_watch_parent_exits_when_the_parent_ends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import multiprocessing
    import threading

    from generator import generate

    class Parent:
        joined = False

        def join(self) -> None:
            self.joined = True

    parent = Parent()
    exited = threading.Event()
    codes: list[int] = []

    def fake_exit(code: int) -> None:
        codes.append(code)
        exited.set()

    monkeypatch.setattr(multiprocessing, "parent_process", lambda: parent)
    monkeypatch.setattr(os, "_exit", fake_exit)
    generate.watch_parent()
    assert exited.wait(5)
    assert parent.joined
    assert codes == [1]


_ORPHAN_SCRIPT = """
import multiprocessing, sys, time
from generator import Generator

if __name__ == "__main__":
    generator = Generator(workers=2)
    generator.start()
    print(*(p.pid for p in multiprocessing.active_children()), flush=True)
    time.sleep(60)
"""


@pytest.mark.skipif(os.name != "posix", reason="checks liveness with os.kill")
def test_worker_processes_exit_when_the_parent_is_killed() -> None:
    import subprocess
    import sys
    import time
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    parent = subprocess.Popen(
        [sys.executable, "-c", _ORPHAN_SCRIPT],
        cwd=root,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert parent.stdout is not None
        workers = [int(pid) for pid in parent.stdout.readline().split()]
    finally:
        parent.kill()
        parent.wait()
    assert workers

    def alive(pid: int) -> bool:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True

    deadline = time.monotonic() + 15
    while any(map(alive, workers)) and time.monotonic() < deadline:
        time.sleep(0.05)
    lingering = [pid for pid in workers if alive(pid)]
    for pid in lingering:
        os.kill(pid, 9)
    assert not lingering
