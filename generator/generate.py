from __future__ import annotations

import multiprocessing
import os
import random
import threading
import time
from collections import deque
from collections.abc import Iterator
from concurrent.futures import (
    Executor,
    Future,
    ProcessPoolExecutor,
    ThreadPoolExecutor,
)
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from analysis import ProofMetrics, proof_metrics
from board import Board, Grid, OpeningPolicy, protected_cells
from proof import ProofChecker
from solver import Oracle, Proof, Solver, Tier
from solver.fast import FastScore, FastSolver

from .difficulty import Difficulty

Backend = Literal["process", "thread"]
# Layouts a hex request may try, per layout a square one may: on a hex
# board deductions above Zero and Full come up more rarely, so a floor
# takes more layouts to meet.
HEX_RESEED_FACTOR = 4


class GenerationFailed(RuntimeError):
    """Raised when no board was found within the budget."""


@dataclass(frozen=True, slots=True)
class GenerationRequest:
    """Everything that determines a generated board.

    ``hex`` asks for a board of hexagons (``Grid.hex``).
    """

    width: int
    height: int
    mines: int
    first_click: int
    difficulty: Difficulty
    policy: OpeningPolicy = OpeningPolicy.OPENING
    seed: int | str = 0
    hex: bool = False

    def __post_init__(self) -> None:
        """Validate that the mines fit outside the protected area.

        Raises:
            ValueError: The request is impossible.
        """
        grid = self.grid
        if not 0 <= self.first_click < grid.size:
            raise ValueError("First click is off the board")
        protected = protected_cells(grid, self.first_click, self.policy)
        if not 0 <= self.mines <= grid.size - len(protected):
            raise ValueError("Mines do not fit outside the protected area")

    @property
    def grid(self) -> Grid:
        """Return the board's geometry.

        Returns:
            The grid, square or hex.
        """
        return Grid(self.width, self.height, self.hex)


@dataclass(frozen=True, slots=True)
class GenerationStats:
    """Describe the work generation took."""

    repairs: int
    reseeds: int
    solves: int
    elapsed_ms: float


@dataclass(frozen=True, slots=True)
class GeneratedBoard:
    """A published board with its verified proof."""

    request: GenerationRequest
    board: Board
    proof: Proof
    available: tuple[int, ...]
    stats: GenerationStats

    def metrics(self) -> ProofMetrics:
        """Compute the proof's complexity metrics.

        Returns:
            Proof metrics.
        """
        return proof_metrics(self.proof, self.board.grid, self.available)


@dataclass(frozen=True, slots=True)
class AttemptResult:
    """Outcome of one seeded layout's local search.

    ``mines`` is the chosen layout, or None when the budget ran out.
    """

    mines: frozenset[int] | None
    repairs: int
    solves: int


@dataclass(frozen=True, slots=True)
class SearchSettings:
    """Budget settings for one attempt's local search."""

    repair_factor: int = 2
    moves_per_round: int = 12


def run_attempt(
    request: GenerationRequest, attempt: int, settings: SearchSettings
) -> AttemptResult:
    """Run the local search for one seeded layout.

    This is a pure function of its arguments, so attempts can run in any
    process and in any order.

    Args:
        request: Generation request.
        attempt: Attempt index; seeds the layout and the search.
        settings: Search budget.

    Returns:
        The chosen layout (or None) and the work it took.
    """
    grid = request.grid
    protected = protected_cells(grid, request.first_click, request.policy)
    movable = [c for c in grid.cells() if c not in protected]
    rng = random.Random(f"{request.seed}:{attempt}")
    mines = set(rng.sample(movable, request.mines))
    fast = _fast_solver(
        request.width, request.height, request.difficulty.max_tier, request.hex
    )
    scorer = _Scorer(request, fast)
    found = _search(mines, movable, scorer, rng, settings)
    return AttemptResult(found, scorer.repairs, scorer.solves)


@dataclass(slots=True)
class _Scorer:
    """Score layouts for one attempt and count the work done.

    ``solves`` counts every layout scored; ``repairs`` counts the trial
    swaps the search makes, which it records itself.
    """

    request: GenerationRequest
    fast: FastSolver
    repairs: int = 0
    solves: int = 0

    def evaluate(self, layout: set[int]) -> tuple[FastScore, tuple[int, int]]:
        """Score a layout by ``(cells decided, -floor deficit)``.

        Args:
            layout: Mine cells.

        Returns:
            The fast solver's result and the layout's score.
        """
        self.solves += 1
        result = self.fast.score(layout, self.request.first_click)
        deficit = self.request.difficulty.deficit_from_counts(result.steps_by_rule)
        return result, (result.decided, -deficit)


@lru_cache(maxsize=16)
def _fast_solver(width: int, height: int, tier: Tier, hex: bool = False) -> FastSolver:
    return FastSolver(Grid(width, height, hex), tier)


def warm_worker() -> None:
    """Load the compiled kernels in a worker process before it is needed."""
    grid = Grid(3, 3)
    for tier in Tier:
        _fast_solver(3, 3, tier).score(frozenset({0}), grid.cell(2, 2))


def _exit_when_parent_dies(parent: multiprocessing.process.BaseProcess) -> None:
    """Block until the parent process ends, then end this process.

    Args:
        parent: The process that started this worker.
    """
    parent.join()
    os._exit(1)


def watch_parent() -> None:
    """Exit this worker process as soon as its parent process dies.

    A worker whose parent is killed (for example with SIGKILL, or by a
    crash) would otherwise keep running its current attempt and linger.
    The watchdog is a daemon thread that waits on the parent's sentinel,
    a pipe on POSIX and a process handle on Windows, so it costs nothing
    while the parent lives. It does nothing outside a child process.
    """
    parent = multiprocessing.parent_process()
    if parent is None:
        return
    threading.Thread(
        target=_exit_when_parent_dies,
        args=(parent,),
        name="parent-watchdog",
        daemon=True,
    ).start()


def init_process_worker() -> None:
    """Start the parent watchdog, then warm the kernels."""
    watch_parent()
    warm_worker()


class Generator:
    """Build no-guess boards by solver-guided repair.

    With ``workers > 1``, seeded attempts run in parallel and the
    lowest-numbered successful attempt wins, which is exactly what the
    sequential loop picks: boards, proofs and statistics are identical
    either way. The pool is created on first use and kept until ``close``.
    ``start(background=True)`` starts it ahead of time without blocking;
    until it is warm, ``generate`` runs attempts in this process instead
    of waiting for it.

    ``backend="process"`` (the default) runs attempts in worker processes;
    ``backend="thread"`` runs them on threads, which the GIL-free scoring
    kernel allows. Threads start almost instantly, but processes are
    faster once warm because the search loop between kernel calls is
    Python and holds the GIL. Worker processes exit by themselves if
    this process dies without closing the pool (see ``watch_parent``).
    """

    def __init__(
        self,
        repair_factor: int = 2,
        max_reseeds: int = 50,
        moves_per_round: int = 12,
        workers: int = 1,
        backend: Backend = "process",
    ) -> None:
        """Initialize the generator.

        Args:
            repair_factor: Repair attempts allowed per mine, per layout.
            max_reseeds: Fresh layouts tried before giving up.
            moves_per_round: Candidate moves tried before taking a
                sideways move.
            workers: Parallel workers for attempts; 1 runs
                everything in this process.
            backend: ``"process"`` runs attempts in worker processes;
                ``"thread"`` runs them on threads in this process (the
                scoring kernel releases the GIL, the search loop does not).

        Raises:
            ValueError: ``workers`` is below 1, or ``backend`` is unknown.
        """
        if workers < 1:
            raise ValueError("workers must be at least 1")
        if backend not in ("process", "thread"):
            raise ValueError(f"Unknown backend {backend!r}")
        self._backend: Backend = backend
        self._settings = SearchSettings(repair_factor, moves_per_round)
        self._max_reseeds = max_reseeds
        self._workers = workers
        self._pool: Executor | None = None
        # Guards the pool and the background start against ``close``.
        self._lock = threading.Lock()
        self._warmup: Future[None] | None = None
        self._checker = ProofChecker()

    @property
    def workers(self) -> int:
        """Return the number of worker processes.

        Returns:
            Worker count; 1 means sequential.
        """
        return self._workers

    def start(self, *, background: bool = False) -> None:
        """Load the kernels and start the worker pool now, not on first use.

        The kernels are loaded in this process first, then in every
        worker. With an empty Numba cache this compiles them once, here,
        and the workers load the result from the cache.

        Args:
            background: Do the work on a daemon thread and return at
                once. Until it finishes (or if it fails), ``generate``
                runs attempts in this process instead of waiting for the
                pool. A second background start does nothing.
        """
        if not background:
            self._warm(None)
            return
        with self._lock:
            if self._warmup is not None:
                return
            warmup: Future[None] = Future()
            self._warmup = warmup
        threading.Thread(
            target=self._warm_in_background,
            args=(warmup,),
            name="generator-warm-up",
            daemon=True,
        ).start()

    @property
    def ready(self) -> bool:
        """Return whether ``generate`` would use the worker pool now.

        Returns:
            False while a background start is running or after it
            failed, and always False with one worker.
        """
        return self._workers > 1 and not self._warming()

    def close(self) -> None:
        """Shut down the worker pool, if one was started.

        A background start still running stops without creating a pool.
        """
        with self._lock:
            self._warmup = None
            pool, self._pool = self._pool, None
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)

    def __enter__(self) -> Generator:
        """Enter a context that closes the pool on exit.

        Returns:
            This generator.
        """
        return self

    def __exit__(self, *exc: object) -> None:
        """Close the pool.

        Args:
            *exc: Exception details, ignored.
        """
        self.close()

    @property
    def backend(self) -> Backend:
        """Return how parallel attempts run.

        Returns:
            ``"process"`` or ``"thread"``.
        """
        return self._backend

    def _warm(self, warmup: Future[None] | None) -> None:
        # Loads the kernels here, then starts and warms the pool. A
        # background start (``warmup``) that ``close`` has replaced stops
        # before creating a pool.
        warm_worker()
        with self._lock:
            if warmup is not None and self._warmup is not warmup:
                return
            pool = self._ensure_pool()
        if pool is not None:
            for future in [pool.submit(warm_worker) for _ in range(self._workers)]:
                future.result()

    def _warm_in_background(self, warmup: Future[None]) -> None:
        # The outcome goes to ``warmup``: a failure leaves generation in
        # this process rather than surfacing on a thread no one joins.
        try:
            self._warm(warmup)
        except Exception as exc:
            warmup.set_exception(exc)
        else:
            warmup.set_result(None)

    def _warming(self) -> bool:
        # True while a background start runs, or after it failed.
        warmup = self._warmup
        return warmup is not None and (
            not warmup.done() or warmup.exception() is not None
        )

    def _ensure_pool(self) -> Executor | None:
        # Callers hold ``_lock``.
        if self._workers == 1:
            return None
        if self._pool is None:
            if self._backend == "thread":
                self._pool = ThreadPoolExecutor(
                    max_workers=self._workers, initializer=warm_worker
                )
            else:
                self._pool = ProcessPoolExecutor(
                    max_workers=self._workers,
                    mp_context=multiprocessing.get_context("spawn"),
                    initializer=init_process_worker,
                )
        return self._pool

    def generate(self, request: GenerationRequest) -> GeneratedBoard:
        """Generate a verified board.

        Args:
            request: Generation request.

        Returns:
            Board, proof and statistics.

        Raises:
            GenerationFailed: Every layout exhausted its repair budget.
        """
        started = time.perf_counter()
        repairs = solves = 0
        for attempt, outcome in enumerate(self._attempts(request)):
            repairs += outcome.repairs
            solves += outcome.solves
            if outcome.mines is None:
                continue
            board = Board(request.grid, outcome.mines)
            oracle = Oracle(board)
            solver = Solver(request.difficulty.max_tier)
            result = solver.solve(oracle.start(request.first_click), oracle)
            assert result.solved and request.difficulty.floor_met(result.steps), (
                "FastSolver disagrees with Solver"
            )
            proof = Proof(request.first_click, result.steps)
            self._checker.check(board, proof, request.policy)
            stats = GenerationStats(
                repairs=repairs,
                reseeds=attempt,
                solves=solves,
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
            )
            return GeneratedBoard(request, board, proof, result.available, stats)
        raise GenerationFailed(
            f"No board after {self._layouts(request)} layouts for {request}"
        )

    def _layouts(self, request: GenerationRequest) -> int:
        # Hex boards meet a floor less often per layout, so they get more.
        factor = HEX_RESEED_FACTOR if request.hex else 1
        return (self._max_reseeds + 1) * factor

    def _attempts(self, request: GenerationRequest) -> Iterator[AttemptResult]:
        # Yields attempt outcomes in attempt order until the caller stops.
        total = self._layouts(request)
        # While the pool warms up, run here: waiting could take seconds,
        # and the attempts, so the result, are the same either way.
        pool = None
        if not self._warming():
            with self._lock:
                pool = self._ensure_pool()
        if pool is None:
            for attempt in range(total):
                yield run_attempt(request, attempt, self._settings)
            return
        pending: deque[Future[AttemptResult]] = deque()
        submitted = 0
        try:
            while submitted < total or pending:
                while submitted < total and len(pending) < self._workers:
                    pending.append(
                        pool.submit(run_attempt, request, submitted, self._settings)
                    )
                    submitted += 1
                yield pending.popleft().result()
        finally:
            for future in pending:
                future.cancel()


def _search(
    mines: set[int],
    movable: list[int],
    scorer: _Scorer,
    rng: random.Random,
    settings: SearchSettings,
) -> frozenset[int] | None:
    """Local search over layouts: first solvability, then the floor.

    A layout is scored by ``(cells decided, -floor deficit)``, computed
    by the Numba ``FastSolver``, which reproduces ``Solver`` exactly
    (enforced by parity tests). Stuck layouts get frontier repairs;
    solved layouts below the floor get hardening swaps. Better moves are
    kept; when a whole candidate list holds no better move, one equal
    move is taken to cross plateaus. Returns the chosen layout, or None
    when the budget runs out.
    """
    result, score = scorer.evaluate(mines)
    budget = settings.repair_factor * max(1, scorer.request.mines)
    while not (result.solved and score[1] == 0):
        if result.solved:
            moves = _hardening_moves(mines, movable, rng)
        else:
            moves = _repair_moves(result, mines, movable, rng)[
                : settings.moves_per_round
            ]
        sideways: tuple[set[int], FastScore, tuple[int, int]] | None = None
        accepted = False
        for a, b in moves:
            if budget == 0:
                return None
            budget -= 1
            scorer.repairs += 1
            trial = mines ^ {a, b}
            trial_result, trial_score = scorer.evaluate(trial)
            if trial_score > score:
                mines, result, score = trial, trial_result, trial_score
                accepted = True
                break
            if trial_score == score and sideways is None:
                sideways = (trial, trial_result, trial_score)
        if not accepted:
            if sideways is None:
                return None
            mines, result, score = sideways
    return frozenset(mines)


def _hardening_moves(
    mines: set[int], movable: list[int], rng: random.Random, count: int = 8
) -> list[tuple[int, int]]:
    """List random swaps of a mine with a movable safe cell.

    Random swaps outperformed swaps targeted at lower-tier deductions in
    benchmarks: targeted swaps broke solvability more often.
    """
    safe = [c for c in movable if c not in mines]
    placed = sorted(mines)
    if not safe or not placed:
        return []
    return [(rng.choice(placed), rng.choice(safe)) for _ in range(count)]


def _repair_moves(
    result: FastScore, mines: set[int], movable: list[int], rng: random.Random
) -> list[tuple[int, int]]:
    """List mine-count-preserving swaps around the stuck cells.

    Stuck cells are the frontier, or every unknown cell when the unknown
    cells form pockets with no opened neighbor. Each stuck cell is
    swapped with a cell of the opposite status, preferring unknown cells
    away from the frontier (no opened clue changes there), then other
    stuck cells, then any movable cell.
    """
    unknown = result.unknown
    frontier = result.frontier
    stuck = sorted(frontier or unknown)
    interior = sorted(unknown - frontier)
    rng.shuffle(stuck)
    moves: list[tuple[int, int]] = []
    for cell in stuck:
        is_mine = cell in mines
        for pool in (interior, stuck, movable):
            partners = [c for c in pool if (c in mines) is not is_mine]
            if partners:
                moves.append((cell, rng.choice(partners)))
                break
    return moves
