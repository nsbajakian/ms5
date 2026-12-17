"""Puzzles: find the move from your own games, the flash quiz and lessons.

A ``Puzzle`` is a position and what the player should find in it:

- *Find the move* (``PuzzleKind.FIND``) comes from a recorded game, just
  before a move where the player guessed although a safe cell could be
  proven. Clicking any provably safe cell solves it.
- The *flash quiz* (``PuzzleKind.QUIZ``) is a fresh board of a level,
  shown partway through its proof. The player picks every cell that the
  open numbers prove safe, within ``QUIZ_SECONDS``. Only cells the
  level's own reasoning proves are required; a cell that needs a higher
  rule counts as found if picked, and is never missed.

- A *lesson* puzzle (``PuzzleKind.LESSON``, made in ``game.lessons``) is
  graded like the quiz, without a time limit. The Full lesson asks for
  the mines instead of the safe cells (``Puzzle.mines``).

``grade`` judges the picked cells, and ``PuzzleRunner`` deals puzzles on
a background thread, times them, grades them and writes each attempt to
the practice log. Puzzles never touch the statistics.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from analysis import Explanation, cell_name, explain
from board import Board, Grid, OpeningPolicy
from generator import (
    PRESETS,
    GeneratedBoard,
    GenerationFailed,
    GenerationRequest,
    Generator,
    Level,
    Preset,
)
from solver import RULE_TIERS, Rule, Solver, Tier

from .history import GameRecord
from .moves import without_marks
from .positions import (
    Deductions,
    Position,
    deductions,
    position_at_step,
    position_before,
)
from .practice_log import Attempt, PracticeLog, PuzzleKind
from .replay import ReplayAnalyzer
from .skills import mode_label, proving_rule, report_of

QUIZ_SECONDS = 30.0
# A quiz position asks for at most this many cells when it can.
QUIZ_MAX_CELLS = 8
# Proof points tried for a quiz position before settling for the best.
QUIZ_TRIES = 12
# Fresh boards tried when generation fails.
QUIZ_BOARDS = 3

Canceled = Callable[[], bool]


@dataclass(frozen=True, slots=True)
class Puzzle:
    """A position and what to find in it.

    ``answers`` are all the cells the position proves safe; picking any
    other cell is wrong. ``required`` are the cells that must be picked
    (the quiz) or that the hint points at (find the move: one of the
    first deduction's safe cells is enough). ``proof`` holds the steps
    at the puzzle's own reasoning level, which explain the answers.
    ``rule`` is the hardest rule the required cells need. ``limit`` is
    the time allowed in seconds, if any. ``tier`` is the reasoning tier
    that decides a quiz's required cells (None for find the move), so a
    review can rebuild the puzzle from its logged position. ``mines``
    is True when the cells to find are mines rather than safe cells.
    """

    kind: PuzzleKind
    key: str
    title: str
    position: Position
    answers: frozenset[int]
    required: frozenset[int]
    proof: Deductions
    rule: Rule | None
    limit: float | None = None
    tier: int | None = None
    mines: bool = False

    def explanation(self, cell: int) -> Explanation | None:
        """Explain the deduction that decides a cell.

        Args:
            cell: A cell.

        Returns:
            The explanation, or None when the puzzle's steps do not
            decide the cell.
        """
        step = self.proof.step_for(cell)
        return None if step is None else explain(step, self.position.grid)


@dataclass(frozen=True, slots=True)
class Grade:
    """How the picked cells did.

    ``found`` are picked cells that are provably safe, ``wrong`` picked
    cells that are not, and ``missed`` required cells left unpicked (for
    find the move: the first deduction's cells, when nothing was found).
    """

    found: frozenset[int]
    missed: frozenset[int]
    wrong: frozenset[int]

    @property
    def correct(self) -> bool:
        """Report whether nothing was missed or wrong.

        Returns:
            True for a clean answer.
        """
        return not self.missed and not self.wrong


type Dealer = Callable[[Canceled], Puzzle | None]


def grade(puzzle: Puzzle, picked: Iterable[int]) -> Grade:
    """Judge the cells a player picked.

    Args:
        puzzle: The puzzle.
        picked: Cells picked.

    Returns:
        The grade.
    """
    chosen = frozenset(picked)
    found = chosen & puzzle.answers
    wrong = chosen - puzzle.answers
    if puzzle.kind is PuzzleKind.FIND:
        missed = frozenset() if found else puzzle.required
    else:
        missed = puzzle.required - chosen
    return Grade(found, missed, wrong)


def find_puzzle(position: Position, key: str, title: str) -> Puzzle | None:
    """Make a find-the-move puzzle from a position.

    Args:
        position: What the player saw.
        key: The puzzle's key.
        title: What to call it.

    Returns:
        The puzzle, or None when nothing is provably safe.
    """
    solver = Solver()
    proof = deductions(position, solver)
    first = next((step for step in proof.steps if step.safe), None)
    if first is None:
        return None
    rule = proving_rule(position.state(), first.safe, solver)
    return Puzzle(
        PuzzleKind.FIND, key, title, position, proof.safe, first.safe, proof, rule
    )


def find_puzzles(
    records: Iterable[GameRecord],
    skip: frozenset[str] = frozenset(),
    canceled: Canceled = lambda: False,
) -> Iterator[Puzzle]:
    """Find the missed chances in recorded games, newest game first.

    Only full records whose skill report counts a missed chance are
    replayed. A chance is a move that guessed while a safe cell could be
    proven (the replay's suggestion).

    Args:
        records: History records, oldest first.
        skip: Keys of puzzles to leave out (already solved).
        canceled: Checked between moves; iteration stops when it
            returns True.

    Yields:
        One puzzle per missed chance.
    """
    for record in reversed(list(records)):
        report = report_of(record)
        judged = record.judged_moves
        if record.board is None or judged is None or report is None:
            continue
        # The analyzer leaves out marks and notes; so must the positions.
        moves = without_marks(judged)
        if not any(result.missed for result in report.rules.values()):
            continue
        b = record.board
        board = Board(Grid(b.width, b.height), frozenset(b.mines))
        date = time.strftime("%d %b %Y", time.localtime(record.started))
        title = f"Your {mode_label(record)} game of {date}"
        analyzer = ReplayAnalyzer(board, moves)
        for item in analyzer.analyze_all(canceled):
            key = f"find:{record.id}:{item.index}"
            if item.suggestion is None or key in skip:
                continue
            position = position_before(board, moves, item.index)
            puzzle = find_puzzle(position, key, title)
            # The replay's suggestion came from the same solver and state.
            assert puzzle is not None
            yield puzzle
        if canceled():
            return


def quiz_puzzle(generated: GeneratedBoard, rng: random.Random, title: str) -> Puzzle:
    """Pick a quiz position from a generated board.

    A quiz should exercise the level's own reasoning, so the points tried
    first are those just before a proof step at the level's top tier, in
    random order, then the others. The best of up to ``QUIZ_TRIES``
    positions is used: one whose answers need the top tier, asking for
    at most ``QUIZ_MAX_CELLS`` cells, and fewer cells before more. The
    search stops at the first position that meets both.

    Args:
        generated: A board with its proof.
        rng: Chooses the order of the points.
        title: What to call the puzzle.

    Returns:
        The puzzle.

    Raises:
        ValueError: No point of the proof proves a safe cell at the
            board's level (cannot happen for a board with a proof).
    """
    tier = generated.request.difficulty.max_tier
    level_solver = Solver(max_tier=tier)
    steps = generated.proof.steps
    top = [i for i, step in enumerate(steps) if step.tier == tier]
    rest = [i for i, step in enumerate(steps) if step.tier != tier]
    rng.shuffle(top)
    rng.shuffle(rest)
    best: tuple[tuple[bool, bool, int], Position] | None = None
    for point in (top + rest)[:QUIZ_TRIES]:
        position = position_at_step(generated, point)
        proof = deductions(position, level_solver)
        if not proof.safe:
            continue
        rule = proving_rule(position.state(), proof.safe, level_solver)
        below = rule is None or RULE_TIERS[rule] < tier
        rank = (below, len(proof.safe) > QUIZ_MAX_CELLS, len(proof.safe))
        if best is None or rank < best[0]:
            best = rank, position
        if not rank[0] and not rank[1]:
            break
    if best is None:
        raise ValueError("No point of the proof proves a safe cell")
    _, position = best
    puzzle = quiz_from_position(position, int(tier), f"quiz:{position.key()}", title)
    # The position was chosen for having safe cells at this tier.
    assert puzzle is not None
    return puzzle


def quiz_from_position(
    position: Position, tier: int, key: str, title: str
) -> Puzzle | None:
    """Make a quiz puzzle from a position and the tier that asks the cells.

    The required cells are those the solver proves with rules up to
    ``tier``; every cell the full solver proves is an answer.

    Args:
        position: What the player sees.
        tier: Highest reasoning tier the required cells may need.
        key: The puzzle's key.
        title: What to call the puzzle.

    Returns:
        The puzzle, or None when nothing is provably safe at that tier.
    """
    level_solver = Solver(max_tier=Tier(tier))
    proof = deductions(position, level_solver)
    if not proof.safe:
        return None
    rule = proving_rule(position.state(), proof.safe, level_solver)
    return Puzzle(
        PuzzleKind.QUIZ,
        key,
        title,
        position,
        deductions(position, Solver()).safe,
        proof.safe,
        proof,
        rule,
        QUIZ_SECONDS,
        tier,
    )


def quiz_dealer(
    level: Level,
    seeds: Callable[[], int] = time.time_ns,
    generator: Generator | None = None,
) -> Dealer:
    """Deal quiz puzzles from fresh boards of a level.

    Args:
        level: The level whose boards and reasoning the quiz uses.
        seeds: Seeds for the boards.
        generator: Generator to use; a sequential one if omitted.

    Returns:
        A dealer; it gives None when no board could be generated.
    """
    making = generator or Generator()
    title = f"{level.value.capitalize()} quiz"

    def deal(_canceled: Canceled) -> Puzzle | None:
        fresh = fresh_board(PRESETS[level], seeds, making)
        return None if fresh is None else quiz_puzzle(*fresh, title)

    return deal


def fresh_board(
    preset: Preset, seeds: Callable[[], int], generator: Generator
) -> tuple[GeneratedBoard, random.Random] | None:
    """Generate a board of a preset, trying up to ``QUIZ_BOARDS`` seeds.

    Args:
        preset: The board's size, mines and difficulty.
        seeds: Seeds for the boards.
        generator: Generator to use.

    Returns:
        The board and the random source its seed started (which chose
        the first click), or None when every try failed.
    """
    for _ in range(QUIZ_BOARDS):
        seed = seeds()
        rng = random.Random(seed)
        request = GenerationRequest(
            preset.width,
            preset.height,
            preset.mines,
            rng.randrange(preset.width * preset.height),
            preset.difficulty,
            OpeningPolicy.OPENING,
            seed=seed,
        )
        try:
            return generator.generate(request), rng
        except GenerationFailed:
            continue
    return None


def find_dealer(
    records: Callable[[], Iterable[GameRecord]], log: PracticeLog
) -> Dealer:
    """Deal find-the-move puzzles from the history.

    The history and the log are read on first use, so on the dealing
    thread. Puzzles already solved (a correct attempt in the log) are
    left out.

    Args:
        records: Reads the history, oldest first.
        log: The practice log.

    Returns:
        A dealer; it gives None when no missed chances are left.
    """
    found: list[Iterator[Puzzle]] = []

    def deal(canceled: Canceled) -> Puzzle | None:
        if not found:
            solved = frozenset(
                a.key for a in log.attempts() if a.kind is PuzzleKind.FIND and a.correct
            )
            found.append(find_puzzles(records(), solved, canceled))
        return next(found[0], None)

    return deal


class Stage(StrEnum):
    """Where a puzzle runner is."""

    LOADING = "loading"
    SHOWING = "showing"
    GRADED = "graded"
    EMPTY = "empty"


EMPTY_TEXT: dict[PuzzleKind | None, str] = {
    None: "Nothing is due for review.",
    PuzzleKind.FIND: (
        "No missed chances left to practice. They come from your recorded "
        "games: a move where you guessed although a safe cell could be proven."
    ),
    PuzzleKind.QUIZ: "No board could be generated. Press Next to try again.",
    PuzzleKind.LESSON: "No puzzle could be dealt. Press Next to try again.",
}
LOADING_TEXT: dict[PuzzleKind | None, str] = {
    None: "Looking for puzzles due for review…",
    PuzzleKind.FIND: "Looking for missed chances in your games…",
    PuzzleKind.QUIZ: "Dealing a board…",
    PuzzleKind.LESSON: "Dealing a puzzle…",
}
TASK_TEXT = {
    PuzzleKind.FIND: (
        "You guessed here, but a safe cell could be proven. Click a cell "
        "that the open numbers prove safe."
    ),
    PuzzleKind.QUIZ: (
        "Click every cell that the open numbers prove safe (click again to "
        "take one back), then press Done."
    ),
    PuzzleKind.LESSON: (
        "Click every cell that the open numbers prove safe with this "
        "lesson's rules (click again to take one back), then press Done."
    ),
}
MINES_TEXT = (
    "Click every cell that the open numbers prove to be a mine with this "
    "lesson's rules (click again to take one back), then press Done."
)


class PuzzleRunner:
    """Deal, time and grade puzzles of one kind, and log the attempts.

    Dealing runs on ``executor``; ``poll`` picks the result up and also
    ends a timed puzzle when its time runs out. Clocks are injected:
    ``clock`` is monotonic seconds for timing and ``wall`` gives the
    epoch time stored in the log.
    """

    def __init__(
        self,
        kind: PuzzleKind | None,
        deal: Dealer,
        log: PracticeLog,
        *,
        empty: Callable[[], str] | None = None,
        executor: Executor | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
    ) -> None:
        """Prepare a runner; call ``next`` to deal the first puzzle.

        Args:
            kind: Kind of puzzle dealt; None for a review, which deals
                both kinds and marks its attempts as reviews.
            deal: Makes the next puzzle, or None when there are no more.
            log: Where attempts are written.
            empty: Describes why nothing was dealt, instead of the
                kind's fixed text.
            executor: Runs the dealing; one thread if omitted.
            clock: Monotonic time in seconds.
            wall: Epoch time in seconds.
        """
        self.kind = kind
        self._empty = empty
        self._deal = deal
        self.log = log
        self._executor = executor or ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="puzzles"
        )
        self._clock = clock
        self._wall = wall
        self._pending: Future[Puzzle | None] | None = None
        self._canceled = False
        self._started = 0.0
        self.stage = Stage.EMPTY
        self.puzzle: Puzzle | None = None
        self.picked: frozenset[int] = frozenset()
        self.result: Grade | None = None
        self.seconds = 0.0
        self.attempts = 0
        self.solved = 0
        self.error = ""

    def next(self) -> bool:
        """Deal the next puzzle, unless one is being dealt.

        Returns:
            True when dealing started.
        """
        if self.stage is Stage.LOADING or self._canceled:
            return False
        self.stage = Stage.LOADING
        self.puzzle, self.picked, self.result = None, frozenset(), None
        self._pending = self._executor.submit(self._deal, lambda: self._canceled)
        return True

    def poll(self) -> bool:
        """Pick up a dealt puzzle, and end a timed one whose time is up.

        Returns:
            True when the stage changed.
        """
        pending = self._pending
        if pending is not None and pending.done():
            self._pending = None
            try:
                puzzle = pending.result()
            except Exception as error:  # shown to the player, not raised
                self.error = f"Could not deal a puzzle: {error}"
                puzzle = None
            self.puzzle = puzzle
            self.stage = Stage.EMPTY if puzzle is None else Stage.SHOWING
            self._started = self._clock()
            return True
        if self.stage is Stage.SHOWING and self.remaining() == 0:
            self.finish()
            return True
        return False

    def remaining(self) -> float | None:
        """Return the time left on a timed puzzle being shown.

        Returns:
            Seconds left (never below 0), or None when nothing is timed.
        """
        if self.stage is not Stage.SHOWING or self.puzzle is None:
            return None
        if self.puzzle.limit is None:
            return None
        return max(0.0, self.puzzle.limit - (self._clock() - self._started))

    def pick(self, cell: int) -> bool:
        """Pick a hidden cell, or take back a picked one (not find the move).

        Find the move is graded at the first pick.

        Args:
            cell: The cell clicked.

        Returns:
            True when the pick counted.
        """
        puzzle = self.puzzle
        if self.stage is not Stage.SHOWING or puzzle is None:
            return False
        if cell in puzzle.position.opened:
            return False
        self.picked = self.picked ^ {cell}
        if puzzle.kind is PuzzleKind.FIND:
            self.finish()
        return True

    def finish(self) -> Grade | None:
        """Grade the picks and log the attempt.

        Returns:
            The grade, or None when no puzzle is being shown.
        """
        puzzle = self.puzzle
        if self.stage is not Stage.SHOWING or puzzle is None:
            return None
        self.seconds = self._clock() - self._started
        if puzzle.limit is not None:
            self.seconds = min(self.seconds, puzzle.limit)
        result = grade(puzzle, self.picked)
        self.result, self.stage = result, Stage.GRADED
        self.attempts += 1
        self.solved += result.correct
        data: dict[str, Any] = {
            "rule": None if puzzle.rule is None else puzzle.rule.value,
            "required": len(puzzle.required),
        }
        if puzzle.tier is not None:
            data["tier"] = puzzle.tier
        if self.kind is None:
            data["review"] = True
        attempt = Attempt.new(
            kind=puzzle.kind,
            key=puzzle.key,
            ended=self._wall(),
            seconds=self.seconds,
            position=puzzle.position,
            picked=sorted(self.picked),
            found=len(result.found),
            missed=len(result.missed),
            wrong=len(result.wrong),
            data=data,
        )
        try:
            self.log.append(attempt)
        except OSError as error:
            self.error = f"The attempt could not be saved: {error}"
        return result

    def explanation(self) -> Explanation | None:
        """Explain the answer once the puzzle is graded.

        Returns:
            The deduction behind the first missed cell, or else behind the
            first found one; None before grading or when neither has one.
        """
        if self.result is None or self.puzzle is None:
            return None
        cells = sorted(self.result.missed) or sorted(self.result.found)
        return next(
            (e for c in cells if (e := self.puzzle.explanation(c)) is not None), None
        )

    def text(self) -> str:
        """Describe the current stage for the window's panel.

        Returns:
            Plain text.
        """
        if self.stage is Stage.LOADING:
            return LOADING_TEXT[self.kind]
        if self.stage is Stage.EMPTY or self.puzzle is None:
            if self.error:
                return self.error
            return EMPTY_TEXT[self.kind] if self._empty is None else self._empty()
        puzzle = self.puzzle
        if self.stage is Stage.SHOWING:
            task = MINES_TEXT if puzzle.mines else TASK_TEXT[puzzle.kind]
            return f"{puzzle.title}. {task}"
        result = self.result
        assert result is not None
        lines = [self._verdict(puzzle, result)]
        item = self.explanation()
        if item is not None:
            lines.append(f"{item.rule.value}: {item.text}")
        lines.append(f"Solved {self.solved} of {self.attempts} this sitting.")
        if self.error:
            lines.append(self.error)
        return "\n".join(lines)

    def _verdict(self, puzzle: Puzzle, result: Grade) -> str:
        grid = puzzle.position.grid
        if puzzle.kind is PuzzleKind.FIND:
            (cell,) = self.picked
            name = cell_name(grid, cell)
            if result.found:
                return f"Right: {name} is provably safe."
            return f"{name} cannot be proven safe here."
        parts = [
            f"Found {len(result.found & puzzle.required)} of {len(puzzle.required)}"
        ]
        extra = len(result.found - puzzle.required)
        if extra:
            scope = "lesson" if puzzle.kind is PuzzleKind.LESSON else "level"
            parts.append(f"{extra} more beyond this {scope}")
        if result.wrong:
            parts.append(f"{len(result.wrong)} not provable")
        return f"{', '.join(parts)}, in {self.seconds:.1f} s."

    def close(self) -> None:
        """Stop dealing; a puzzle being dealt is dropped."""
        self._canceled = True
        self._executor.shutdown(wait=False, cancel_futures=True)
