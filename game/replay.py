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

from analysis import Explanation, cell_name, efficiency, explain, minimum_clicks
from board import Board, Grid
from solver import (
    KnowledgeState,
    ProbabilityEngine,
    ProbabilityResult,
    ProbabilityStatus,
    ProofStep,
    Solver,
)

from .moves import (
    NON_OPENING_KINDS,
    Move,
    MoveKind,
    marked_cells,
    noted_cells,
    opened_cells,
)


class Verdict(StrEnum):
    """How a move looked to the solver."""

    OPENING = "opening"
    FORCED = "forced"
    GUESS = "guess"
    UNKNOWN = "unknown"
    RETRACTED = "retracted"


# Moves that are not judged: those that take something back, and notes,
# which claim nothing about their cell.
RETRACTING_KINDS = frozenset(
    {MoveKind.UNFLAG, MoveKind.UNMARK, MoveKind.NOTE, MoveKind.UNNOTE, MoveKind.UNDO}
)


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

    ``risk`` is the chance that the move was wrong: for an opening, the
    highest mine probability among the cells it opened (a chord can open
    several); for a flag, the probability that the cell is not a mine.
    It is None when no exact probabilities were available. A flag
    judged ``GUESS`` is an assumption the player could not prove.
    ``odds`` is the full probability result for the position before the
    move. ``wrong_flags`` lists flags that were not on mines: the flag
    placed by a flag move, or the flags a chord relied on.
    A safe mark is judged the other way round: ``risk`` is the chance
    that the cell is a mine, a mark that the opened cells prove safe is
    ``FORCED``, and ``wrong_marks`` holds the marked cell when it was a
    mine.
    """

    index: int
    move: Move
    verdict: Verdict
    risk: Fraction | None = None
    odds: ProbabilityResult | None = None
    suggestion: Suggestion | None = None
    wrong_flags: tuple[int, ...] = ()
    wrong_marks: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class ReplaySummary:
    """Totals over a whole game.

    ``moves``, ``forced``, ``guesses``, ``unknown`` and ``missed`` count
    the actions that opened cells, undone ones included. ``survival`` is
    the chance that a player who took the same risks would have survived
    every guess. ``fatal`` is the move that ended the game and ``undone``
    counts losing moves that were taken back.
    ``flags`` counts flags placed, of which ``assumptions`` could not be
    proven and ``wrong_flags`` were not on mines. ``marks``,
    ``mark_assumptions`` and ``wrong_marks`` say the same of safe marks.
    """

    moves: int
    forced: int
    guesses: int
    unknown: int
    missed: int
    survival: Fraction
    fatal: int | None
    flags: int = 0
    assumptions: int = 0
    wrong_flags: int = 0
    undone: int = 0
    marks: int = 0
    mark_assumptions: int = 0
    wrong_marks: int = 0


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
        self, canceled: Callable[[], bool] = lambda: False
    ) -> Iterator[MoveAnalysis]:
        """Analyze the moves in order, one at a time.

        Args:
            canceled: Checked before each move; the analysis stops
                when it returns True.

        Yields:
            One analysis per move.
        """
        for index, move in enumerate(self._moves):
            if canceled():
                return
            opened = opened_cells(self._moves[:index])
            revealed = {cell: self._board.clue(cell) for cell in opened}
            yield self._analyze(index, move, revealed)

    def _analyze(
        self, index: int, move: Move, revealed: Mapping[int, int]
    ) -> MoveAnalysis:
        if move.kind in RETRACTING_KINDS:
            return MoveAnalysis(index, move, Verdict.RETRACTED)
        flagging = move.kind is MoveKind.FLAG
        marking = move.kind is MoveKind.MARK
        if not revealed and not (flagging or marking):
            return MoveAnalysis(index, move, Verdict.OPENING)
        grid = self._board.grid
        wrong = self._wrong_flags(move, revealed)
        wrong_marks = (move.cell,) if marking and self._board.is_mine(move.cell) else ()
        state = KnowledgeState(grid, self._board.mine_count, revealed)
        odds = self._engine.analyze(state)
        if odds.status is ProbabilityStatus.EXACT:
            if flagging:
                risk = 1 - odds.mine_probability[move.cell]
            else:
                risk = max(odds.mine_probability[cell] for cell in move.targets)
            verdict = Verdict.FORCED if risk == 0 else Verdict.GUESS
            suggestion = (
                None if flagging or marking or not risk else self._suggest(state, move)
            )
            return MoveAnalysis(
                index, move, verdict, risk, odds, suggestion, wrong, wrong_marks
            )
        # Region too large for exact odds: the solver's own proof steps
        # can still show that the move was forced.
        steps = self._solver.solve(state).steps
        proven: frozenset[int] = frozenset().union(
            *(step.mines if flagging else step.safe for step in steps)
        )
        verdict = Verdict.FORCED if proven.issuperset(move.targets) else Verdict.UNKNOWN
        return MoveAnalysis(index, move, verdict, None, odds, None, wrong, wrong_marks)

    def _wrong_flags(self, move: Move, revealed: Mapping[int, int]) -> tuple[int, ...]:
        # A chord opens every neighbor that is neither open nor flagged,
        # so the flags it relied on are the hidden neighbors it skipped.
        if move.kind is MoveKind.FLAG:
            flagged: Sequence[int] = move.targets
        elif move.kind is MoveKind.CHORD:
            flagged = [
                n
                for n in self._board.grid.neighbors(move.cell)
                if n not in revealed and n not in move.targets
            ]
        else:
            return ()
        return tuple(cell for cell in flagged if not self._board.is_mine(cell))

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
    flags = [a for a in analyses if a.move.kind is MoveKind.FLAG]
    marks = [a for a in analyses if a.move.kind is MoveKind.MARK]
    opens = [a for a in analyses if a.move.kind not in NON_OPENING_KINDS]
    guesses = [a for a in opens if a.verdict is Verdict.GUESS]
    survival = Fraction(1)
    for item in guesses:
        assert item.risk is not None
        survival *= 1 - item.risk
    # A loss that was undone is followed by more moves.
    last = analyses[-1] if analyses else None
    fatal = last.index if last and last.move.exploded is not None else None
    return ReplaySummary(
        moves=len(opens),
        forced=sum(a.verdict is Verdict.FORCED for a in opens),
        guesses=len(guesses),
        unknown=sum(a.verdict is Verdict.UNKNOWN for a in opens),
        missed=sum(a.suggestion is not None for a in guesses),
        survival=survival,
        fatal=fatal,
        flags=len(flags),
        assumptions=sum(a.verdict is Verdict.GUESS for a in flags),
        wrong_flags=sum(bool(a.wrong_flags) for a in flags),
        undone=sum(a.move.kind is MoveKind.UNDO for a in analyses),
        marks=len(marks),
        mark_assumptions=sum(a.verdict is Verdict.GUESS for a in marks),
        wrong_marks=sum(bool(a.wrong_marks) for a in marks),
    )


def _percent(value: Fraction) -> str:
    return f"{float(value):.0%}"


def _action(move: Move, grid: Grid) -> str:
    name = cell_name(grid, move.cell)
    if move.kind is MoveKind.CHORD:
        return f"chorded {name}"
    if move.kind is MoveKind.AUTO:
        return "played an auto step"
    if move.kind is MoveKind.FLAG:
        return f"flagged {name}"
    if move.kind is MoveKind.UNFLAG:
        return f"removed the flag on {name}"
    if move.kind is MoveKind.MARK:
        return f"marked {name} as safe"
    if move.kind is MoveKind.UNMARK:
        return f"removed the mark on {name}"
    if move.kind is MoveKind.NOTE:
        return f"put a note on {name}"
    if move.kind is MoveKind.UNNOTE:
        return f"removed the note on {name}"
    if move.kind is MoveKind.UNDO:
        return "undid the losing move"
    return f"opened {name}"


def narrate(item: MoveAnalysis, grid: Grid) -> str:
    """Describe one move in plain language.

    Args:
        item: Analysis of the move.
        grid: Board geometry, for cell names.

    Returns:
        A short paragraph for the replay panel.
    """
    text = _narrate(item, grid)
    if item.move.kind is MoveKind.CHORD and item.wrong_flags:
        names = ", ".join(cell_name(grid, cell) for cell in item.wrong_flags)
        text += f" It relied on a wrong flag at {names}."
    return text


def _narrate_flag(item: MoveAnalysis) -> str:
    verdict = "The flag was wrong." if item.wrong_flags else "The flag was right."
    if item.verdict is Verdict.FORCED:
        return "Provably a mine."
    if item.verdict is Verdict.UNKNOWN:
        return (
            "The position is too large to judge exactly, and the solver "
            f"found no proof that this was a mine. {verdict}"
        )
    assert item.risk is not None
    if item.risk == 1:
        return f"A bad assumption: this cell was provably safe. {verdict}"
    chance = _percent(1 - item.risk)
    return f"An assumption: not provable, {chance} chance of a mine. {verdict}"


def _narrate_mark(item: MoveAnalysis) -> str:
    verdict = "The mark was wrong." if item.wrong_marks else "The mark was right."
    if item.verdict is Verdict.FORCED:
        return "Provably safe."
    if item.verdict is Verdict.UNKNOWN:
        return (
            "The position is too large to judge exactly, and the solver "
            f"found no proof that this was safe. {verdict}"
        )
    assert item.risk is not None
    if item.risk == 1:
        return f"A bad assumption: this cell was provably a mine. {verdict}"
    chance = _percent(item.risk)
    return f"An assumption: not provable, {chance} chance of a mine. {verdict}"


def _narrate(item: MoveAnalysis, grid: Grid) -> str:
    head = f"Move {item.index + 1}: {_action(item.move, grid)}."
    if item.verdict is Verdict.RETRACTED:
        return head
    if item.move.kind is MoveKind.FLAG:
        return f"{head} {_narrate_flag(item)}"
    if item.move.kind is MoveKind.MARK:
        return f"{head} {_narrate_mark(item)}"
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
    if summary.flags:
        text += (
            f" Flags: {summary.flags} placed, {summary.assumptions} not "
            f"provable, {summary.wrong_flags} wrong."
        )
    if summary.marks:
        text += (
            f" Safe marks: {summary.marks} placed, {summary.mark_assumptions} "
            f"not provable, {summary.wrong_marks} wrong."
        )
    if summary.undone:
        text += f" Losing moves undone: {summary.undone}."
    if summary.fatal is not None:
        text += f" The game ended on move {summary.fatal + 1}."
    return text


def describe_clicks(board: Board, moves: Sequence[Move]) -> str:
    """Compare a game's clicks with the fewest that would have sufficed.

    Args:
        board: The game's board.
        moves: The game's moves, oldest first.

    Returns:
        A sentence for the end of the replay; empty when no click was made.
    """
    clicks = sum(m.kind in (MoveKind.REVEAL, MoveKind.CHORD) for m in moves)
    minimum = minimum_clicks(board)
    ratio = efficiency(minimum, clicks)
    if ratio is None:
        return ""
    if moves and moves[-1].exploded is not None:
        return f"Clicks: {clicks}; opening every safe cell takes at least {minimum}."
    return f"Clicks: {clicks} against a minimum of {minimum} ({ratio:.0%} efficient)."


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
        self._flags: frozenset[int] = frozenset()
        self._marks: frozenset[int] = frozenset()
        self._notes: frozenset[int] = frozenset()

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
        played = self._moves[: self.position]
        self._revealed = MappingProxyType(
            {cell: self._board.clue(cell) for cell in opened_cells(played)}
        )
        flags: set[int] = set()
        for move in played:
            if move.kind is MoveKind.FLAG:
                flags.add(move.cell)
            elif move.kind is MoveKind.UNFLAG:
                flags.discard(move.cell)
        self._flags = frozenset(flags)
        self._marks = marked_cells(played)
        self._notes = noted_cells(played)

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
        """Return the player's flags at this position.

        Returns:
            Flagged cells.
        """
        return self._flags

    @property
    def marks(self) -> frozenset[int]:
        """Return the player's safe marks at this position.

        Returns:
            Marked cells.
        """
        return self._marks

    @property
    def notes(self) -> frozenset[int]:
        """Return the player's notes at this position.

        Returns:
            Noted cells.
        """
        return self._notes

    @property
    def exploded(self) -> int | None:
        """Return the mine hit by the move just played, if it hit one.

        Returns:
            Cell id, or None when the last move played was safe.
        """
        return self._moves[self.position - 1].exploded if self.position else None

    @property
    def finished(self) -> bool:
        """Report whether the last position is shown.

        Returns:
            True at the last position.
        """
        return self.position == self.length
