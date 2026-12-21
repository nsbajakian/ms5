from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from analysis import Explanation, explain
from board import Board, Grid
from generator import (
    PRESETS,
    GeneratedBoard,
    GenerationRequest,
    Generator,
    Level,
    Preset,
)
from solver import KnowledgeState, ProofStep, Solver

from .custom import CustomBoard, VerifiedBoard
from .moves import Move, MoveKind, marked_cells, noted_cells, opened_cells

BoardFactory = Callable[[int], GeneratedBoard]


class GameStatus(StrEnum):
    """Lifecycle of one game."""

    READY = "ready"
    PLAYING = "playing"
    WON = "won"
    LOST = "lost"


@dataclass(frozen=True, slots=True)
class Hint:
    """The next deduction available to the player.

    ``wrong_flags`` lists flagged cells that are not mines; when a step
    exists, only those among the step's cells are listed.
    """

    step: ProofStep | None
    explanation: Explanation | None
    wrong_flags: frozenset[int]


class Game:
    """Pure game rules: reveal, flag, mark, chord, win and loss.

    A mark is the player's "I think this is safe", the third state of a
    hidden cell. A note is a fourth state with no meaning of its own (the
    player's reminder). A cell holds at most one of a flag, a mark and a
    note, opening it clears its mark or note, and marks and notes change
    neither chords nor the counter.

    The board is generated on the first reveal, so the first click is
    always safe. A custom board from the editor has its own first click:
    until it is opened, reveals of other cells are ignored. Times are
    supplied by the caller in seconds.
    """

    def __init__(
        self,
        width: int,
        height: int,
        mines: int,
        factory: BoardFactory,
        hex: bool = False,
    ) -> None:
        """Initialize a game that has not started.

        Args:
            width: Board width.
            height: Board height.
            mines: Mine count.
            factory: Builds the board for a given first click.
            hex: Play on hexagons.
        """
        self._grid = Grid(width, height, hex)
        self._mine_total = mines
        self._factory = factory
        self._generated: GeneratedBoard | None = None
        self._revealed: dict[int, int] = {}
        self._flags: set[int] = set()
        self._marks: set[int] = set()
        self._notes: set[int] = set()
        self._status = GameStatus.READY
        self._exploded: int | None = None
        self._started_at: float | None = None
        self._ended_at: float | None = None
        self._solver = Solver()
        self._moves: list[Move] = []
        # False once moves were played that the record does not cover.
        self._complete = True
        # The editor's board this game plays, if it is a custom game.
        self._custom: VerifiedBoard | None = None
        # The cell a game from a board code must start from.
        self._start: int | None = None

    @classmethod
    def for_level(
        cls, level: Level, seed: int | str = 0, generator: Generator | None = None
    ) -> Game:
        """Create a game using a preset level.

        Args:
            level: Difficulty level.
            seed: Generation seed.
            generator: Generator to use, e.g. a shared parallel one; a
                sequential one is made if omitted.

        Returns:
            New game.
        """
        return cls.for_preset(PRESETS[level], seed, generator)

    @classmethod
    def for_preset(
        cls, preset: Preset, seed: int | str = 0, generator: Generator | None = None
    ) -> Game:
        """Create a game of any size and difficulty, such as a drill.

        Args:
            preset: Board size, mine count and difficulty.
            seed: Generation seed.
            generator: Generator to use, e.g. a shared parallel one; a
                sequential one is made if omitted.

        Returns:
            New game.
        """
        generator = generator or Generator()

        def factory(click: int) -> GeneratedBoard:
            request = GenerationRequest(
                preset.width,
                preset.height,
                preset.mines,
                click,
                preset.difficulty,
                seed=seed,
                hex=preset.hex,
            )
            return generator.generate(request)

        return cls(preset.width, preset.height, preset.mines, factory, preset.hex)

    @classmethod
    def for_request(
        cls, request: GenerationRequest, generator: Generator | None = None
    ) -> Game:
        """Create a game of one generated board, such as a board code's.

        It starts only at the request's first click.

        Args:
            request: The board's request, seed and first click included.
            generator: Generator to use; a sequential one if omitted.

        Returns:
            New game.
        """
        generator = generator or Generator()

        def factory(_click: int) -> GeneratedBoard:
            return generator.generate(request)

        game = cls(request.width, request.height, request.mines, factory, request.hex)
        game._start = request.first_click
        return game

    @classmethod
    def for_custom(cls, verified: VerifiedBoard) -> Game:
        """Create a game of a no-guess board from the editor.

        It starts only at the board's own first click.

        Args:
            verified: The board and its checked proof.

        Returns:
            New game.
        """
        custom = verified.board
        generated = verified.generated

        def factory(_click: int) -> GeneratedBoard:
            return generated

        game = cls(custom.width, custom.height, len(custom.mines), factory)
        game._custom = verified
        return game

    @classmethod
    def restore(
        cls,
        generated: GeneratedBoard,
        *,
        revealed: list[int],
        flags: list[int],
        status: GameStatus,
        exploded: int | None,
        started_at: float,
        now: float,
        moves: Sequence[Move] = (),
        custom: CustomBoard | None = None,
    ) -> Game:
        """Rebuild a game in progress from saved state.

        Args:
            generated: The game's board and proof.
            revealed: Opened cells.
            flags: Flagged cells.
            status: Saved status (not READY).
            exploded: Mine that ended a lost game.
            started_at: Start time on the caller's clock.
            now: Current time; a finished game ends here.
            moves: Recorded moves; empty for a save without a history.
            custom: The editor's board, when ``generated`` was built
                from it.

        Returns:
            Restored game.

        Raises:
            ValueError: The saved state is inconsistent with the board.
        """
        board = generated.board
        grid = board.grid
        if status is GameStatus.READY:
            raise ValueError("A saved game has already started")
        if any(not 0 <= c < grid.size or board.is_mine(c) for c in revealed):
            raise ValueError("Saved opened cells include a mine")
        if any(not 0 <= c < grid.size for c in flags) or set(flags) & set(revealed):
            raise ValueError("Saved flags are invalid")
        if (status is GameStatus.LOST) != (exploded is not None) or (
            exploded is not None and not board.is_mine(exploded)
        ):
            raise ValueError("Saved loss does not match the board")
        _check_moves(moves, revealed, exploded)

        def no_new_boards(click: int) -> GeneratedBoard:
            raise AssertionError("A restored game never generates")

        game = cls(grid.width, grid.height, board.mine_count, no_new_boards, grid.hex)
        game._generated = generated
        game._revealed = {cell: board.clue(cell) for cell in revealed}
        game._flags = set(flags)
        game._marks = set(marked_cells(moves)) - game._flags - set(revealed)
        game._notes = set(noted_cells(moves)) - game._flags - set(revealed)
        game._status = status
        game._exploded = exploded
        game._started_at = started_at
        game._ended_at = now if game.finished else None
        game._moves = list(moves)
        game._complete = bool(moves)
        if custom is not None:
            game._custom = VerifiedBoard(custom, generated)
        return game

    @property
    def custom(self) -> VerifiedBoard | None:
        """Return the editor's board this game plays.

        Returns:
            The board and its proof, or None for a generated board.
        """
        return self._custom

    @property
    def start_cell(self) -> int | None:
        """Return the cell the game must start from, before it starts.

        Returns:
            A custom board's first click, or a board code's, while the
            game is ready; None otherwise, when any cell may be opened.
        """
        if self._status is not GameStatus.READY:
            return None
        if self._custom is not None:
            return self._custom.board.first_click
        return self._start

    @property
    def grid(self) -> Grid:
        """Return the board geometry.

        Returns:
            Grid.
        """
        return self._grid

    @property
    def status(self) -> GameStatus:
        """Return the game status.

        Returns:
            Current status.
        """
        return self._status

    @property
    def generated(self) -> GeneratedBoard | None:
        """Return the generated board, once the game has started.

        Returns:
            Generated board, or None before the first reveal.
        """
        return self._generated

    @property
    def board(self) -> Board | None:
        """Return the mine layout, once the game has started.

        Returns:
            Board, or None before the first reveal.
        """
        return None if self._generated is None else self._generated.board

    @property
    def revealed(self) -> Mapping[int, int]:
        """Return opened cells and their clues.

        Returns:
            Read-only mapping.
        """
        return MappingProxyType(self._revealed)

    @property
    def flags(self) -> frozenset[int]:
        """Return flagged cells.

        Returns:
            Flagged cells.
        """
        return frozenset(self._flags)

    @property
    def marks(self) -> frozenset[int]:
        """Return cells marked as safe.

        Returns:
            Marked cells.
        """
        return frozenset(self._marks)

    @property
    def notes(self) -> frozenset[int]:
        """Return cells that carry a note.

        Returns:
            Noted cells.
        """
        return frozenset(self._notes)

    @property
    def exploded(self) -> int | None:
        """Return the mine that ended the game, if any.

        Returns:
            Cell id or None.
        """
        return self._exploded

    @property
    def mines_left(self) -> int:
        """Return mines minus flags, as shown on the counter.

        Returns:
            Counter value; negative when over-flagged.
        """
        return self._mine_total - len(self._flags)

    @property
    def finished(self) -> bool:
        """Determine whether the game is over.

        Returns:
            True when won or lost.
        """
        return self._status in (GameStatus.WON, GameStatus.LOST)

    @property
    def moves(self) -> tuple[Move, ...]:
        """Return the moves played so far, oldest first.

        Returns:
            Recorded moves.
        """
        return tuple(self._moves)

    @property
    def replayable(self) -> bool:
        """Report whether the record covers every opened cell.

        False for a game loaded from a save that has no history, even
        after more moves are played.

        Returns:
            True when the game has a complete, non-empty move record.
        """
        return self._complete and bool(self._moves)

    def elapsed(self, now: float) -> float:
        """Return seconds played.

        Args:
            now: Current time in seconds.

        Returns:
            Elapsed seconds; frozen once the game ends.
        """
        if self._started_at is None:
            return 0.0
        end = self._ended_at if self._ended_at is not None else now
        return end - self._started_at

    def resume_clock(self, paused_at: float, now: float) -> None:
        """Exclude the time between ``paused_at`` and ``now`` from play.

        Used after loading a save (the clock is restored as of the moment
        loading began, and regenerating the board must not count as play)
        and when a paused game resumes.

        Args:
            paused_at: When the clock stopped counting.
            now: Current time in seconds.

        Raises:
            ValueError: ``now`` is earlier than ``paused_at``.
        """
        if now < paused_at:
            raise ValueError("Cannot resume the clock before it was paused")
        shift = now - paused_at
        if self._started_at is not None:
            self._started_at += shift
        if self._ended_at is not None:
            self._ended_at += shift

    def reveal(self, cell: int, now: float) -> frozenset[int]:
        """Open a cell, cascading through zeros.

        Args:
            cell: Cell to open.
            now: Current time in seconds.

        Returns:
            Cells opened by this action.
        """
        if self.finished or cell in self._flags or cell in self._revealed:
            return frozenset()
        start = self.start_cell
        if start is not None and cell != start:
            return frozenset()
        if self._generated is None:
            self._generated = self._factory(cell)
            self._started_at = now
            self._status = GameStatus.PLAYING
        return self._open(self._generated.board, MoveKind.REVEAL, cell, [cell], now)

    def chord(self, cell: int, now: float) -> frozenset[int]:
        """Open the unflagged neighbors of a satisfied number.

        Args:
            cell: An opened number whose flags match its clue.
            now: Current time in seconds.

        Returns:
            Cells opened by this action.
        """
        generated = self._generated
        if generated is None or self.finished or cell not in self._revealed:
            return frozenset()
        neighbors = self._grid.neighbors(cell)
        if sum(1 for n in neighbors if n in self._flags) != self._revealed[cell]:
            return frozenset()
        targets = [
            n for n in neighbors if n not in self._flags and n not in self._revealed
        ]
        return self._open(generated.board, MoveKind.CHORD, cell, targets, now)

    def toggle_flag(self, cell: int, now: float) -> bool:
        """Flag or unflag an unopened cell.

        Flagging a marked or noted cell takes its mark or note away first.

        Args:
            cell: Cell to toggle.
            now: Current time in seconds.

        Returns:
            True when the cell is now flagged.
        """
        if self.finished or cell in self._revealed:
            return False
        if cell in self._flags:
            self._record(MoveKind.UNFLAG, cell, now)
            return False
        self._clear_mark(cell, now)
        self._record(MoveKind.FLAG, cell, now)
        return True

    def toggle_mark(self, cell: int, now: float) -> bool:
        """Mark or unmark an unopened cell as safe.

        Marking a flagged or noted cell takes its flag or note away first.

        Args:
            cell: Cell to toggle.
            now: Current time in seconds.

        Returns:
            True when the cell is now marked.
        """
        if self.finished or cell in self._revealed:
            return False
        if cell in self._marks:
            self._record(MoveKind.UNMARK, cell, now)
            return False
        if cell in self._flags:
            self._record(MoveKind.UNFLAG, cell, now)
        self._clear_mark(cell, now)
        self._record(MoveKind.MARK, cell, now)
        return True

    def cycle_mark(self, cell: int, now: float) -> None:
        """Step an unopened cell through mark, note and back to hidden.

        A flagged cell is marked, losing its flag.

        Args:
            cell: Cell to change.
            now: Current time in seconds.
        """
        if self.finished or cell in self._revealed:
            return
        if cell in self._marks:
            self._record(MoveKind.UNMARK, cell, now)
            self._record(MoveKind.NOTE, cell, now)
        elif cell in self._notes:
            self._record(MoveKind.UNNOTE, cell, now)
        else:
            self.toggle_mark(cell, now)

    def _clear_mark(self, cell: int, now: float) -> None:
        # A cell carries one marking at a time.
        if cell in self._marks:
            self._record(MoveKind.UNMARK, cell, now)
        elif cell in self._notes:
            self._record(MoveKind.UNNOTE, cell, now)

    def cycle(self, cell: int, now: float) -> None:
        """Step an unopened cell through hidden, flag, mark, hidden.

        Args:
            cell: Cell to change.
            now: Current time in seconds.
        """
        if cell in self._flags or cell in self._marks:
            self.toggle_mark(cell, now)
        else:
            self.toggle_flag(cell, now)

    def _record(self, kind: MoveKind, cell: int, now: float) -> None:
        # Flags and marks change one cell's state and open nothing.
        states = {
            MoveKind.FLAG: (self._flags, True),
            MoveKind.UNFLAG: (self._flags, False),
            MoveKind.MARK: (self._marks, True),
            MoveKind.UNMARK: (self._marks, False),
            MoveKind.NOTE: (self._notes, True),
            MoveKind.UNNOTE: (self._notes, False),
        }
        cells, add = states[kind]
        if add:
            cells.add(cell)
        else:
            cells.remove(cell)
        self._moves.append(Move(kind, cell, (cell,), (), None, self.elapsed(now)))

    def hint(self) -> Hint:
        """Find the simplest useful deduction from what the player has seen.

        Flags are ignored, since they may be wrong. A step is useful if it
        proves a hidden cell safe or proves an unflagged cell a mine.

        Returns:
            Hint; empty when the game is not in progress.
        """
        generated = self._generated
        if generated is None or self._status is not GameStatus.PLAYING:
            return Hint(None, None, frozenset())
        wrong = frozenset(self._flags - generated.board.mines)
        for step in self._solver.solve(self.knowledge()).steps:
            if step.safe or step.mines - self._flags:
                relevant = wrong & (step.premise_cells | step.conclusions)
                return Hint(step, explain(step, self._grid), relevant)
        return Hint(None, None, wrong)

    def auto_step(self, now: float) -> Hint:
        """Play the next hint: flag its mines and open its safe cells.

        Args:
            now: Current time in seconds.

        Returns:
            The hint that was played.
        """
        hint = self.hint()
        generated = self._generated
        if hint.step is None or generated is None:
            return hint
        for cell in sorted(hint.step.mines - self._flags):
            self.toggle_flag(cell, now)
        for cell in sorted(hint.step.safe & self._flags):
            self.toggle_flag(cell, now)
        safe = sorted(hint.step.safe)
        self._open(generated.board, MoveKind.AUTO, min(safe, default=-1), safe, now)
        return hint

    @property
    def can_undo(self) -> bool:
        """Report whether the losing move can be taken back.

        False for a lost game loaded from a save without a history: which
        cells the losing move opened is not known.

        Returns:
            True when the game was lost and its last move is recorded.
        """
        return (
            self._status is GameStatus.LOST
            and bool(self._moves)
            and self._moves[-1].exploded is not None
        )

    def undo(self, now: float) -> bool:
        """Take back the losing move and carry on playing.

        The cells that move opened close again and flags stay. The record
        keeps the move, followed by an undo, and the time since the loss
        does not count as play.

        Args:
            now: Current time in seconds.

        Returns:
            True when a move was undone; False when ``can_undo`` is not.
        """
        if not self.can_undo:
            return False
        fatal = self._moves[-1]
        assert fatal.exploded is not None and self._ended_at is not None
        for cell in fatal.opened:
            del self._revealed[cell]
        self.resume_clock(self._ended_at, now)
        self._moves.append(
            Move(
                MoveKind.UNDO,
                fatal.exploded,
                (fatal.exploded,),
                (),
                None,
                self.elapsed(now),
            )
        )
        self._ended_at = None
        self._exploded = None
        self._status = GameStatus.PLAYING
        return True

    def knowledge(self) -> KnowledgeState:
        """Return what the player has seen, ignoring flags.

        Returns:
            Knowledge state built from opened cells only.
        """
        return KnowledgeState(self._grid, self._mine_total, self._revealed)

    def _open(
        self, board: Board, kind: MoveKind, cell: int, targets: list[int], now: float
    ) -> frozenset[int]:
        opened: list[int] = []
        exploded: int | None = None
        stack = list(targets)
        while stack:
            current = stack.pop()
            if current in self._revealed or current in self._flags:
                continue
            if board.is_mine(current):
                self._status = GameStatus.LOST
                self._exploded = exploded = current
                self._ended_at = now
                break
            clue = board.clue(current)
            self._revealed[current] = clue
            self._marks.discard(current)
            self._notes.discard(current)
            opened.append(current)
            if clue == 0:
                stack.extend(self._grid.neighbors(current))
        if targets:
            self._moves.append(
                Move(
                    kind,
                    cell,
                    tuple(targets),
                    tuple(opened),
                    exploded,
                    self.elapsed(now),
                )
            )
        if (
            exploded is None
            and len(self._revealed) == self._grid.size - board.mine_count
        ):
            self._status = GameStatus.WON
            self._ended_at = now
            self._flags = set(board.mines)
        return frozenset(opened)


def _check_moves(
    moves: Sequence[Move], revealed: Sequence[int], exploded: int | None
) -> None:
    """Check that saved moves reproduce the saved position.

    Args:
        moves: Recorded moves; none means the save has no history.
        revealed: Saved opened cells.
        exploded: Saved exploded mine, if any.

    Raises:
        ValueError: The moves open other cells than ``revealed``, open a
            cell twice, undo something other than a loss, or disagree with
            the saved loss.
    """
    if not moves:
        return
    for index, move in enumerate(moves):
        if move.kind is MoveKind.UNDO and (
            index == 0 or moves[index - 1].exploded != move.cell
        ):
            raise ValueError("A saved undo does not follow a loss")
    opened = opened_cells(moves)
    if len(opened) != len(set(opened)) or set(opened) != set(revealed):
        raise ValueError("Saved moves do not match the opened cells")
    # Losses that were not undone.
    undone = {i - 1 for i, move in enumerate(moves) if move.kind is MoveKind.UNDO}
    blasts = [
        move.exploded
        for i, move in enumerate(moves)
        if move.exploded is not None and i not in undone
    ]
    if blasts != ([] if exploded is None else [exploded]):
        raise ValueError("Saved moves do not match the loss")
