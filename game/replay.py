"""Replay analysis: what the solver knew before each move of a finished game.

The analysis uses only the opened cells at each point (flags are
ignored, as in hints), so it judges every move on what the player could
see. It needs no Tk and is meant to run in a background thread: results
come out one move at a time.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from types import MappingProxyType

from analysis import Explanation, cell_name, explain
from board import Board, Grid
from solver import (
    KnowledgeState,
    ProbabilityEngine,
    ProbabilityResult,
    ProbabilityStatus,
    ProofStep,
    Solver,
)

from .moves import Move, MoveKind


class Verdict(StrEnum):
    """How a move looked to the solver."""

    OPENING = "opening"
    FORCED = "forced"
    GUESS = "guess"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Suggestion:
    """A provably safe move that was available instead of a guess.

    ``cell`` is the safe cell of the step's conclusions nearest to the
    move that was played.
    """

    cell: int
    step: ProofStep
    explanation: Explanation


@dataclass(frozen=True, slots=True)
class MoveAnalysis:
    """The solver's view of one move.

    ``risk`` is the highest mine probability among the cells the move
    opened (a chord can open several); it is None when no exact
    probabilities were available. ``odds`` is the full probability
    result for the position before the move.
    """

    index: int
    move: Move
    verdict: Verdict
    risk: Fraction | None = None
    odds: ProbabilityResult | None = None
    suggestion: Suggestion | None = None


@dataclass(frozen=True, slots=True)
class ReplaySummary:
    """Totals over a whole game.

    ``survival`` is the chance that a player who took the same risks
    would have survived every guess.
    """

    moves: int
    forced: int
    guesses: int
    unknown: int
    missed: int
    survival: Fraction
    fatal: int | None


class ReplayAnalyzer:
    """Judge each move of a game against the solver and the probabilities."""

    def __init__(
        self,
        board: Board,
        moves: Sequence[Move],
        engine: ProbabilityEngine | None = None,
        solver: Solver | None = None,
    ) -> None:
        """Prepare an analysis.

        Args:
            board: The game's board.
            moves: The game's moves, oldest first.
            engine: Probability engine; a default one if omitted.
            solver: Solver for suggestions; a default one if omitted.
        """
        self._board = board
        self._moves = tuple(moves)
        self._engine = engine if engine is not None else ProbabilityEngine()
        self._solver = solver if solver is not None else Solver()

    def analyze_all(
        self, cancelled: Callable[[], bool] = lambda: False
    ) -> Iterator[MoveAnalysis]:
        """Analyze the moves in order, one at a time.

        Args:
            cancelled: Checked before each move; the analysis stops
                when it returns True.

        Yields:
            One analysis per move.
        """
        revealed: dict[int, int] = {}
        for index, move in enumerate(self._moves):
            if cancelled():
                return
            yield self._analyze(index, move, revealed)
            revealed.update({cell: self._board.clue(cell) for cell in move.opened})

    def _analyze(
        self, index: int, move: Move, revealed: Mapping[int, int]
    ) -> MoveAnalysis:
        if not revealed:
            return MoveAnalysis(index, move, Verdict.OPENING)
        grid = self._board.grid
        state = KnowledgeState(grid, self._board.mine_count, revealed)
        odds = self._engine.analyze(state)
        if odds.status is ProbabilityStatus.EXACT:
            risk = max(odds.mine_probability[cell] for cell in move.targets)
            verdict = Verdict.FORCED if risk == 0 else Verdict.GUESS
            suggestion = self._suggest(state, move) if risk else None
            return MoveAnalysis(index, move, verdict, risk, odds, suggestion)
        # Region too large for exact odds: the solver's own proof steps
        # can still show that the move was forced.
        proven: frozenset[int] = frozenset().union(
            *(step.safe for step in self._solver.solve(state).steps)
        )
        verdict = Verdict.FORCED if proven.issuperset(move.targets) else Verdict.UNKNOWN
        return MoveAnalysis(index, move, verdict, None, odds)

    def _suggest(self, state: KnowledgeState, move: Move) -> Suggestion | None:
        grid = state.grid
        for step in self._solver.solve(state).steps:
            if step.safe:
                px, py = grid.coords(move.cell)

                def distance(cell: int, px: int = px, py: int = py) -> tuple[int, int]:
                    x, y = grid.coords(cell)
                    return ((x - px) ** 2 + (y - py) ** 2, cell)

                cell = min(step.safe, key=distance)
                return Suggestion(cell, step, explain(step, grid))
        return None


def summarize(analyses: Sequence[MoveAnalysis]) -> ReplaySummary:
    """Total up a game's analyses.

    Args:
        analyses: Analyses of every move, oldest first.

    Returns:
        Counts, the survival chance and the index of a fatal move.
    """
    guesses = [a for a in analyses if a.verdict is Verdict.GUESS]
    survival = Fraction(1)
    for item in guesses:
        assert item.risk is not None
        survival *= 1 - item.risk
    fatal = next((a.index for a in analyses if a.move.exploded is not None), None)
    return ReplaySummary(
        moves=len(analyses),
        forced=sum(a.verdict is Verdict.FORCED for a in analyses),
        guesses=len(guesses),
        unknown=sum(a.verdict is Verdict.UNKNOWN for a in analyses),
        missed=sum(a.suggestion is not None for a in guesses),
        survival=survival,
        fatal=fatal,
    )


def _percent(value: Fraction) -> str:
    return f"{float(value):.0%}"


def _action(move: Move, grid: Grid) -> str:
    name = cell_name(grid, move.cell)
    if move.kind is MoveKind.CHORD:
        return f"chorded {name}"
    if move.kind is MoveKind.AUTO:
        return "played an auto step"
    return f"opened {name}"


def narrate(item: MoveAnalysis, grid: Grid) -> str:
    """Describe one move in plain language.

    Args:
        item: Analysis of the move.
        grid: Board geometry, for cell names.

    Returns:
        A short paragraph for the replay panel.
    """
    head = f"Move {item.index + 1}: {_action(item.move, grid)}."
    outcome = " It was a mine." if item.move.exploded is not None else ""
    if item.verdict is Verdict.OPENING:
        return f"{head} The first click is always safe."
    if item.verdict is Verdict.FORCED:
        return f"{head} Provably safe: the solver could deduce it."
    if item.verdict is Verdict.UNKNOWN:
        return (
            f"{head} The position is too large to judge exactly, and the "
            f"solver found no proof that this was safe.{outcome}"
        )
    assert item.risk is not None
    text = f"{head} A guess: {_percent(item.risk)} chance of a mine.{outcome}"
    if item.suggestion is None:
        return f"{text} No provably safe move was found."
    safe = cell_name(grid, item.suggestion.cell)
    reason = item.suggestion.explanation.text
    return f"{text} You should have played {safe}, which was provably safe. {reason}"


def narrate_summary(summary: ReplaySummary) -> str:
    """Describe the whole game in plain language.

    Args:
        summary: Totals for the game.

    Returns:
        A short paragraph for the replay window.
    """
    text = (
        f"{summary.moves} moves: {summary.forced} provably safe, "
        f"{summary.guesses} guesses ({summary.missed} with a safe alternative)"
    )
    if summary.unknown:
        text += f", {summary.unknown} not judged"
    text += f". Chance of surviving those guesses: {_percent(summary.survival)}."
    if summary.fatal is not None:
        text += f" The game ended on move {summary.fatal + 1}."
    return text


class ReplayBoard:
    """A board position that moves through a game, for drawing replays.

    It has the read-only view of a game that the board canvas draws.
    Position ``p`` shows the board before move ``p``; the last position
    shows the finished board.
    """

    def __init__(self, board: Board, moves: Sequence[Move]) -> None:
        """Start at the position before the first move.

        Args:
            board: The game's board.
            moves: The game's moves, oldest first.
        """
        self._board = board
        self._moves = tuple(moves)
        self.position = 0
        self._revealed: Mapping[int, int] = MappingProxyType({})

    @property
    def length(self) -> int:
        """Return the number of moves.

        Returns:
            Move count; positions run from 0 to this value.
        """
        return len(self._moves)

    @property
    def moves(self) -> tuple[Move, ...]:
        """Return the game's moves.

        Returns:
            Moves, oldest first.
        """
        return self._moves

    def show(self, position: int) -> None:
        """Move to a position.

        Args:
            position: Number of moves already played, clamped to range.
        """
        self.position = max(0, min(position, self.length))
        self._revealed = MappingProxyType(
            {
                cell: self._board.clue(cell)
                for move in self._moves[: self.position]
                for cell in move.opened
            }
        )

    @property
    def grid(self) -> Grid:
        """Return the board geometry.

        Returns:
            Grid.
        """
        return self._board.grid

    @property
    def board(self) -> Board:
        """Return the board.

        Returns:
            Board; mines are shown only once the last position is reached.
        """
        return self._board

    @property
    def revealed(self) -> Mapping[int, int]:
        """Return the opened cells at this position.

        Returns:
            Clue of each opened cell.
        """
        return self._revealed

    @property
    def flags(self) -> frozenset[int]:
        """Return the flags shown, always none.

        Returns:
            An empty set.
        """
        return frozenset()

    @property
    def exploded(self) -> int | None:
        """Return the mine that ended the game, once it has been played.

        Returns:
            Cell id, or None before the last position or after a win.
        """
        if self.position < self.length:
            return None
        return self._moves[-1].exploded if self._moves else None

    @property
    def finished(self) -> bool:
        """Report whether the last position is shown.

        Returns:
            True at the last position.
        """
        return self.position == self.length
