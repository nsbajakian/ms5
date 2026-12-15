from __future__ import annotations

import random
import time
from dataclasses import dataclass

from board import Board, Grid, OpeningPolicy, protected_cells
from proof import ProofChecker
from solver import Oracle, Proof, Solver, SolveResult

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


class Generator:
    """Build no-guess boards by solver-guided repair."""

    def __init__(
        self, repair_factor: int = 2, max_reseeds: int = 50, moves_per_round: int = 12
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
        counters = {"repairs": 0, "solves": 0}

        for attempt in range(self._max_reseeds + 1):
            rng = random.Random(f"{request.seed}:{attempt}")
            mines = set(rng.sample(candidates, request.mines))
            board, result = self._search(grid, mines, request, solver, rng, counters)
            if result is None:
                continue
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
        rng: random.Random,
        counters: dict[str, int],
    ) -> tuple[Board, SolveResult | None]:
        """Local search over layouts: first solvability, then the floor.

        A layout is scored by ``(cells decided, -floor deficit)``.
        Stuck layouts get frontier repairs; solved layouts below the
        floor get hardening swaps. Better moves are kept; when a whole
        candidate list holds no better move, one equal move is taken to
        cross plateaus. Returns ``None`` as the result when the budget
        runs out.
        """
        difficulty = request.difficulty
        protected = protected_cells(grid, request.first_click, request.policy)
        movable = [c for c in grid.cells() if c not in protected]

        def evaluate(layout: set[int]) -> tuple[Board, SolveResult, tuple[int, int]]:
            counters["solves"] += 1
            board = Board(grid, frozenset(layout))
            oracle = Oracle(board)
            result = solver.solve(oracle.start(request.first_click), oracle)
            return board, result, (_known(result), -difficulty.deficit(result.steps))

        board, result, score = evaluate(mines)
        budget = self._repair_factor * max(1, request.mines)
        while not (result.solved and score[1] == 0):
            if result.solved:
                moves = _hardening_moves(mines, movable, rng)
            else:
                moves = _repair_moves(result, mines, rng)[: self._moves_per_round]
            sideways: tuple[set[int], Board, SolveResult, tuple[int, int]] | None = None
            accepted = False
            for a, b in moves:
                if budget == 0:
                    return board, None
                budget -= 1
                counters["repairs"] += 1
                trial = mines ^ {a, b}
                trial_board, trial_result, trial_score = evaluate(trial)
                if trial_score > score:
                    mines, board, result, score = (
                        trial,
                        trial_board,
                        trial_result,
                        trial_score,
                    )
                    accepted = True
                    break
                if trial_score == score and sideways is None:
                    sideways = (trial, trial_board, trial_result, trial_score)
            if not accepted:
                if sideways is None:
                    return board, None
                mines, board, result, score = sideways
        return board, result


def _known(result: SolveResult) -> int:
    state = result.state
    return len(state.revealed) + len(state.mines)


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
    result: SolveResult, mines: set[int], rng: random.Random
) -> list[tuple[int, int]]:
    """List mine-count-preserving swaps around the stuck frontier.

    Each move swaps a stuck frontier cell with an unknown cell of the
    opposite status, preferring cells away from the frontier so that no
    other opened clue changes.
    """
    state = result.state
    frontier = sorted(state.frontier())
    interior = sorted(state.unknown - state.frontier())
    rng.shuffle(frontier)
    moves: list[tuple[int, int]] = []
    for cell in frontier:
        is_mine = cell in mines
        far = [c for c in interior if (c in mines) is not is_mine]
        # Every stuck frontier cell shares an undecided constraint with a
        # cell of the opposite status, so ``near`` is never empty.
        near = [c for c in frontier if (c in mines) is not is_mine]
        moves.append((cell, rng.choice(far or near)))
    return moves
