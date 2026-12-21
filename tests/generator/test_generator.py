from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from board import OpeningPolicy
from generator import (
    PRESETS,
    Difficulty,
    GeneratedBoard,
    GenerationFailed,
    GenerationRequest,
    Generator,
    Level,
)
from generator.generate import Backend
from proof import ProofChecker
from solver import Oracle, Rule, Solver, Tier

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
    # Counts by rule: Zero, Full, Subset, Overlap, Region, Global.
    assert capped.deficit_from_counts([5, 0, 2, 0, 0, 0]) == 0
    assert capped.deficit_from_counts([5, 0, 4, 0, 0, 0]) == 2
    assert capped.deficit_from_counts([5, 0, 1, 1, 0, 0]) == 1
    assert capped.deficit_from_counts([5, 0, 0, 0, 0, 0]) == 1
    # A count per rule, no fewer: a short list is refused, not truncated.
    with pytest.raises(ValueError):
        capped.deficit_from_counts([5, 0, 2, 0, 0])
    # Intermediate stays below Advanced's floor on both counts.
    inter = PRESETS[Level.INTERMEDIATE].difficulty
    adv = PRESETS[Level.ADVANCED].difficulty
    assert inter.max_top_steps is not None and inter.max_overlap is not None
    assert inter.max_top_steps < adv.min_top_steps
    assert inter.max_overlap < adv.min_overlap


def test_difficulty_focus() -> None:
    drill = Difficulty(Tier.T1, focus=Rule.SUBSET, min_focus_steps=3)
    assert drill.deficit_from_counts([9, 9, 1, 5, 0, 0]) == 2
    assert drill.deficit_from_counts([0, 0, 3, 0, 0, 0]) == 0
    with pytest.raises(ValueError, match="above the tier ceiling"):
        Difficulty(Tier.T0, focus=Rule.SUBSET)
    with pytest.raises(ValueError, match="needs a focus rule"):
        Difficulty(Tier.T1, min_focus_steps=1)


def test_generation_meets_a_focus_floor() -> None:
    difficulty = Difficulty(Tier.T1, focus=Rule.SUBSET, min_focus_steps=3)
    request = GenerationRequest(9, 9, 12, 40, difficulty, seed=1)
    generated = Generator(max_reseeds=4).generate(request)
    subset = sum(1 for step in generated.proof.steps if step.rule is Rule.SUBSET)
    assert subset >= 3
    assert difficulty.floor_met(generated.proof.steps)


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


def _same_board(first: GeneratedBoard, second: GeneratedBoard) -> bool:
    return (first.board, first.proof, first.available) == (
        second.board,
        second.proof,
        second.available,
    ) and (first.stats.repairs, first.stats.reseeds, first.stats.solves) == (
        second.stats.repairs,
        second.stats.reseeds,
        second.stats.solves,
    )


def _wait_until(condition: Callable[[], bool], seconds: float = 60) -> bool:
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)
    return condition()


def _gate_warm_up(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    # Kernel warm-up (in this process and in thread workers) blocks until
    # the returned event is set.
    from generator import generate

    gate = threading.Event()
    monkeypatch.setattr(generate, "warm_worker", lambda: gate.wait(60))
    return gate


def test_background_start_generates_here_until_the_pool_is_warm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Advanced seed 4 needs three reseeds: the in-process fallback and the
    # pool must still agree on the winning attempt and the statistics.
    request = _request(Level.ADVANCED, 4)
    expected = Generator().generate(request)
    gate = _gate_warm_up(monkeypatch)
    with Generator(workers=2, backend="thread") as generator:
        generator.start(background=True)
        generator.start(background=True)  # a second start does nothing
        assert not generator.ready
        warming = generator.generate(request)
        assert generator._pool is None  # generated without the pool
        gate.set()
        assert _wait_until(lambda: generator.ready)
        pooled = generator.generate(request)
        assert generator._pool is not None
    assert _same_board(warming, expected)
    assert _same_board(pooled, expected)


def test_background_start_with_worker_processes() -> None:
    request = _request(Level.ADVANCED, 4)
    expected = Generator().generate(request)
    with Generator(workers=2) as generator:
        generator.start(background=True)
        assert _wait_until(lambda: generator.ready)
        assert _same_board(generator.generate(request), expected)


def test_failed_background_start_keeps_generating_here(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from generator import generate

    def broken() -> None:
        raise OSError("cannot start workers")

    monkeypatch.setattr(generate, "warm_worker", broken)
    request = _request(Level.BEGINNER, 2)
    with Generator(workers=2, backend="thread") as generator:
        generator.start(background=True)
        warmup = generator._warmup
        assert warmup is not None
        assert isinstance(warmup.exception(timeout=60), OSError)
        assert not generator.ready
        result = generator.generate(request)
        assert generator._pool is None
    assert _same_board(result, Generator().generate(request))


def test_close_stops_a_background_start_before_the_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gate = _gate_warm_up(monkeypatch)
    generator = Generator(workers=2, backend="thread")
    generator.start(background=True)
    warmup = generator._warmup
    assert warmup is not None
    generator.close()
    gate.set()
    warmup.result(timeout=60)
    assert generator._pool is None
    # Closed, the generator starts its pool on first use as before.
    assert generator.ready
    generator.close()


def test_one_worker_never_uses_a_pool() -> None:
    generator = Generator()
    generator.start(background=True)
    assert not generator.ready
    warmup = generator._warmup
    assert warmup is not None
    warmup.result(timeout=60)
    assert not generator.ready
    assert generator._pool is None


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
import multiprocessing, os, time
from generator import Generator

if __name__ == "__main__":
    generator = Generator(workers=2)
    generator.start()
    workers = [p.pid for p in multiprocessing.active_children()]
    print(os.getpid(), *workers, flush=True)
    time.sleep(60)
"""

# Waits up to a number of seconds, kills any process still running and
# returns the pids it had to kill.
Reaper = Callable[[float], list[int]]

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    def _reaper(pids: list[int]) -> Reaper:
        # A handle, opened while the process runs, stays tied to it even
        # if the pid is reused, and is signaled when the process ends.
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        synchronize, terminate, signaled = 0x00100000, 0x0001, 0
        handles = {
            pid: kernel32.OpenProcess(synchronize | terminate, False, pid)
            for pid in pids
        }
        assert all(handles.values()), ctypes.get_last_error()

        def reap(timeout: float) -> list[int]:
            deadline = time.monotonic() + timeout
            lingering = []
            for pid, handle in handles.items():
                left = max(0, int((deadline - time.monotonic()) * 1000))
                if kernel32.WaitForSingleObject(handle, left) != signaled:
                    lingering.append(pid)
                    kernel32.TerminateProcess(handle, 1)
                kernel32.CloseHandle(handle)
            return lingering

        return reap

else:

    def _alive(pid: int) -> bool:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True

    def _reaper(pids: list[int]) -> Reaper:
        def reap(timeout: float) -> list[int]:
            deadline = time.monotonic() + timeout
            while any(map(_alive, pids)) and time.monotonic() < deadline:
                time.sleep(0.05)
            lingering = [pid for pid in pids if _alive(pid)]
            for pid in lingering:
                os.kill(pid, signal.SIGKILL)
            return lingering

        return reap


def test_worker_processes_exit_when_the_parent_is_killed() -> None:
    root = Path(__file__).resolve().parents[2]
    launched = subprocess.Popen(
        [sys.executable, "-c", _ORPHAN_SCRIPT],
        cwd=root,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert launched.stdout is not None
        parent, *workers = map(int, launched.stdout.readline().split())
        assert workers
        reap = _reaper(workers)
        # Not ``launched.kill()``: in a Windows virtual environment that
        # is a launcher, and the script runs in its child. On Windows
        # any signal here terminates the process outright.
        os.kill(parent, getattr(signal, "SIGKILL", signal.SIGTERM))
    finally:
        launched.kill()
        launched.wait()
    assert not reap(15)


@pytest.mark.parametrize("tier", list(Tier))
def test_an_empty_proof_has_no_steps_at_any_tier(tier: Tier) -> None:
    assert Difficulty(tier, min_top_steps=1).deficit(()) == 1
