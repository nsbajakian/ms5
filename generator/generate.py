from __future__ import annotations

import random
import time
from dataclasses import dataclass

from analysis import ProofMetrics, proof_metrics
from board import Board, Grid, OpeningPolicy, protected_cells
from proof import ProofChecker
from solver import Oracle, Proof, Solver, SolveResult
from solver.fast import FastScore, FastSolver

from .difficulty import Difficulty


class GenerationFailed(RuntimeError):
    """Raised when no board was found within the budget."""


@dataclass(frozen=True, slots=True)
class GenerationRequest:
    """Everything that determines a generated board."""

    width: int
    height: int
    mines: int
    first_click: int
    difficulty: Difficulty
    policy: OpeningPolicy = OpeningPolicy.OPENING
    seed: int | str = 0

    def __post_init__(self) -> None:
        """Validate that the mines fit outside the protected area.

        Raises:
            ValueError: The request is impossible.
        """
        grid = Grid(self.width, self.height)
        if not 0 <= self.first_click < grid.size:
            raise ValueError("First click is off the board")
        protected = protected_cells(grid, self.first_click, self.policy)
        if not 0 <= self.mines <= grid.size - len(protected):
            raise ValueError("Mines do not fit outside the protected area")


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


class Generator:
    """Build no-guess boards by solver-guided repair."""

    def __init__(
        self,
        repair_factor: int = 2,
        max_reseeds: int = 50,
        moves_per_round: int = 12,
    ) -> None:
        """Initialize the generator.

        Args:
            repair_factor: Repair attempts allowed per mine, per layout.
            max_reseeds: Fresh layouts tried before giving up.
            moves_per_round: Candidate moves tried before taking a
                sideways move.
        """
        self._repair_factor = repair_factor
        self._moves_per_round = moves_per_round
        self._max_reseeds = max_reseeds
        self._checker = ProofChecker()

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
        grid = Grid(request.width, request.height)
        protected = protected_cells(grid, request.first_click, request.policy)
        candidates = [c for c in grid.cells() if c not in protected]
        solver = Solver(request.difficulty.max_tier)
        fast = FastSolver(grid, request.difficulty.max_tier)
        counters = {"repairs": 0, "solves": 0}

        for attempt in range(self._max_reseeds + 1):
            rng = random.Random(f"{request.seed}:{attempt}")
            mines = set(rng.sample(candidates, request.mines))
            found = self._search(grid, mines, request, solver, fast, rng, counters)
            if found is None:
                continue
            board, result = found
            proof = Proof(request.first_click, result.steps)
            self._checker.check(board, proof, request.policy)
            stats = GenerationStats(
                repairs=counters["repairs"],
                reseeds=attempt,
                solves=counters["solves"],
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
            )
            return GeneratedBoard(request, board, proof, result.available, stats)
        raise GenerationFailed(
            f"No board after {self._max_reseeds + 1} layouts for {request}"
        )

    def _search(
        self,
        grid: Grid,
        mines: set[int],
        request: GenerationRequest,
        solver: Solver,
        fast: FastSolver,
        rng: random.Random,
        counters: dict[str, int],
    ) -> tuple[Board, SolveResult] | None:
        """Local search over layouts: first solvability, then the floor.

        A layout is scored by ``(cells decided, -floor deficit)``, computed
        by the Numba ``FastSolver``, which reproduces ``Solver`` exactly
        (enforced by parity tests). Stuck layouts get frontier repairs;
        solved layouts below the floor get hardening swaps. Better moves
        are kept; when a whole candidate list holds no better move, one
        equal move is taken to cross plateaus. The chosen layout is then
        solved once by the Python ``Solver`` to build its proof. Returns
        None when the budget runs out.
        """
        difficulty = request.difficulty
        protected = protected_cells(grid, request.first_click, request.policy)
        movable = [c for c in grid.cells() if c not in protected]

        def evaluate(layout: set[int]) -> tuple[FastScore, tuple[int, int]]:
            counters["solves"] += 1
            result = fast.score(layout, request.first_click)
            deficit = difficulty.deficit_from_counts(
                result.steps_by_tier, result.overlap_steps
            )
            return result, (result.decided, -deficit)

        result, score = evaluate(mines)
        budget = self._repair_factor * max(1, request.mines)
        while not (result.solved and score[1] == 0):
            if result.solved:
                moves = _hardening_moves(mines, movable, rng)
            else:
                moves = _repair_moves(result, mines, movable, rng)[
                    : self._moves_per_round
                ]
            sideways: tuple[set[int], FastScore, tuple[int, int]] | None = None
            accepted = False
            for a, b in moves:
                if budget == 0:
                    return None
                budget -= 1
                counters["repairs"] += 1
                trial = mines ^ {a, b}
                trial_result, trial_score = evaluate(trial)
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

        board = Board(grid, frozenset(mines))
        oracle = Oracle(board)
        solved = solver.solve(oracle.start(request.first_click), oracle)
        assert solved.solved and difficulty.floor_met(solved.steps), (
            "FastSolver disagrees with Solver"
        )
        return board, solved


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
    cells form pockets with no opened neighbour. Each stuck cell is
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
