"""The app's game flow, kept apart from any widgets so it can be tested.

A ``Session`` owns the current game and its level, statistics recording,
the notice shown after a record, saving and loading, and the background
work that generating or loading a board needs. It also decides what the
assists do: which uses mark the game assisted, the probability overlay's
analysis, and when the proof and the replay analysis may be shown. The
UI passes input on, polls the session while it is busy, and draws what
the session holds.

Pausing stops the game clock and hides the board; while paused, moves
and assists are ignored. The session also keeps the game in progress
autosaved (``game.autosave``) and offers it back on the next start.

With ``no_chord`` set, level games are played without chording and
recorded under their own mode (``nochord:<level>``). With ``hex`` set,
level games are played on hex boards (``HEX_PRESETS``) and recorded
under ``hex:<level>``; the two options exclude each other.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any, Final, Literal

from analysis import Explanation, cell_name
from generator import HEX_PRESETS, Generator, Level
from solver import (
    KnowledgeState,
    ProbabilityEngine,
    ProbabilityResult,
    ProbabilityStatus,
    Proof,
    Rule,
)

from .assists import AssistKind
from .autosave import (
    Autosave,
    discard_autosave,
    read_autosave,
    write_autosave,
)
from .bests import Ghost, describe_comparison, ghost_state
from .codes import CodeError, layout_code, read_code, request_code
from .custom import CustomBoard, NotNoGuessError, VerifiedBoard, verify
from .expected import describe_expected
from .game import Game, GameStatus, Hint
from .history import Mode, ModeKind, describe_efficiency
from .levels import level_for
from .misclick import Misclick, edge_neighbors
from .mode_records import describe_records
from .overlays import FlagWarnings, flag_warnings
from .practice import (
    HintLevel,
    describe_region,
    describe_rule,
    open_targets,
    partial_highlight,
    proven_safe,
)
from .save import SaveError, dumps, loads
from .skills import SkillTracker
from .stats import StatsRecorder
from .training import DRILLS, RUNGS, Drill, recommended, rung_of
from .whynot import WhyNot, why_not

GENERATING = "Generating a no-guess board…"
LOADING = "Loading…"
NO_BOARD_YET = "Start a game first: the board is generated on the first click."
NO_HINT = "No hint available."
ASK_WHY_NOT = "Why not? Click a hidden cell to see why it cannot be decided yet."
ODDS_UNAVAILABLE = "  (probabilities unavailable)"
UNDONE = (
    "Move undone. This is practice now: the loss still counts, and nothing "
    "more from this game is recorded."
)
REPLAY_TOO_EARLY = (
    "Replay analysis opens when the game is over: "
    "before that it would give away the solution."
)
REPLAY_NO_MOVES = (
    "This game has no recorded moves to replay: "
    "it was loaded from a save made before moves were kept."
)
NO_RECOMMENDATION = (
    "No recommendation yet: it picks the drill for the rule you miss most, "
    "once the analysis of your games has found a missed deduction."
)
PAUSED = "Paused"
START_HERE = "This board starts at its first click: open the marked cell."
NO_CHORDING = "Chording is off in this game: open the cells one at a time."
RESUMED = "Game resumed."
MISCLICK_NOTED = (
    "Kept as a misclick: the loss counts, but the losing move is not judged "
    "as a missed deduction."
)
AUTOSAVE_UNREADABLE = "The autosaved game could not be read, so it was discarded."
AUTOSAVE_FAILED = "The game could not be autosaved: {error}"
LADDER: Final = "ladder"
STATUS_MESSAGES = {
    GameStatus.READY: "Click anywhere to start",
    GameStatus.PLAYING: "",
    GameStatus.WON: "Solved!",
    GameStatus.LOST: "Boom.",
}


def status_line(game: Game, now: float) -> str:
    """Format the mine counter, the timer and the game's status.

    Args:
        game: Game to describe.
        now: Current time in seconds.

    Returns:
        For example ``"Mines  10   Time   42   "``.
    """
    seconds = int(game.elapsed(now))
    message = STATUS_MESSAGES[game.status]
    return f"Mines {game.mines_left:>3}   Time {seconds:>4}   {message}"


def describe(item: Explanation) -> str:
    """Format an explanation for the player.

    Args:
        item: Explanation.

    Returns:
        ``"Rule: text"``.
    """
    return f"{item.rule.value}: {item.text}"


class Session:
    """Run games for the UI: new games, moves, saving, loading, records.

    Generating the first click's board and loading a save run on
    ``executor`` as background work. While it is pending the session is
    ``busy``, ignores moves, new games, saves and loads, and the status
    line shows what it is doing; ``poll`` finishes the work. Assists are
    ignored while busy too: the first click's board is being built on
    another thread.

    A game is marked assisted (see ``game.stats``) when a hint or an
    auto step is used while it is in progress, when the probability
    overlay analyzes it, when the flag check looks at it, and when its
    proof is shown. Undoing a losing
    move marks it too; the loss stays recorded as it was.
    """

    def __init__(
        self,
        generator: Generator,
        stats: StatsRecorder,
        *,
        say: Callable[[str], None] = lambda _text: None,
        executor: Executor | None = None,
        clock: Callable[[], float] = time.monotonic,
        seeds: Callable[[], int] = time.time_ns,
        level: Level = Level.INTERMEDIATE,
        engine: ProbabilityEngine | None = None,
        skills: SkillTracker | None = None,
        autosave: Path | None = None,
    ) -> None:
        """Start a game at ``level``.

        Args:
            generator: Generator for new and loaded boards.
            stats: Records finished games.
            say: Shows a message to the player.
            executor: Runs background work; one thread if omitted.
            clock: Monotonic time in seconds.
            seeds: Seeds for new games.
            level: Level of the first game.
            engine: Analyzes the probability overlay; a default engine
                if omitted.
            skills: Analyzes recorded games; one with a worker thread
                if omitted. It is given every record and picks up the
                history's unanalyzed games.
            autosave: The autosave file; None turns autosaving off. A
                file left by an earlier run is kept until
                ``saved_game`` offers it and it is resumed or declined.
        """
        self.generator = generator
        self.stats = stats
        self.skills = skills or SkillTracker(stats.history)
        stats.listeners.append(self.skills.submit)
        self.skills.resume()
        self._say = say
        self._executor = executor or ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="session"
        )
        self._clock = clock
        self._seeds = seeds
        self._pending: Future[Any] | None = None
        self._pending_done: Callable[[Future[Any]], None] = lambda _f: None
        self._busy_message = ""
        self.notice = ""
        self.overlay = False
        # Practice: ask before opening what the view does not prove safe.
        self.confirm_risky = False
        # "Why not?": the next cell picked is asked about, not opened.
        self.asking = False
        # A losing click that looks like a misclick, until the player
        # says whether it was one; the loss is recorded after that.
        self.misclick: Misclick | None = None
        # Assist > Warn on wrong flags: outline flags the view disproves.
        self.flag_check = False
        self._safe: tuple[tuple[Game, int], frozenset[int]] | None = None
        # The hint ladder: the last level shown and where it was shown.
        self._ladder: tuple[tuple[Game, int], HintLevel] | None = None
        self.hint_highlight: Explanation | None = None
        self._engine = engine or ProbabilityEngine()
        self._odds: tuple[tuple[Game, int], ProbabilityResult] | None = None
        self.level = level
        # Level games are played without chording, in their own mode.
        self.no_chord = False
        # Level games are played on hex boards, in their own mode.
        self.hex = False
        # What New Game plays besides levels: a drill, the ladder or a
        # custom board from the editor.
        self.training: Drill | Literal["ladder"] | VerifiedBoard | None = None
        # When the game clock was paused, while it is.
        self._paused_at: float | None = None
        self._autosave = autosave
        # The game the autosave holds and its move count when written.
        self._autosaved: tuple[Game, int] | None = None
        self._autosave_failed = False
        # An earlier run's game, offered and not yet resumed or declined.
        self._offer: Autosave | None = None
        self.seed = seeds()
        self._game = self._next_game()[0]
        self.stats.start(self._game, level)

    @property
    def game(self) -> Game:
        """Return the current game.

        Returns:
            Game; replaced by ``new_game`` and by a successful load.
        """
        return self._game

    @property
    def busy(self) -> bool:
        """Return whether background work is pending.

        Returns:
            True from submitting the work until ``poll`` finishes it.
        """
        return self._pending is not None

    @property
    def paused(self) -> bool:
        """Return whether the game is paused.

        Returns:
            True from ``pause`` until ``resume`` or another game.
        """
        return self._paused_at is not None

    @property
    def blocked(self) -> bool:
        """Return whether moves and assists are ignored now.

        Returns:
            True while busy or paused.
        """
        return self.busy or self.paused

    def pause(self) -> bool:
        """Stop the game clock and hide the board.

        Pausing is not an assist: the board is hidden while paused. The
        autosave is brought up to date.

        Returns:
            True when the game was paused; only a game in progress can be.
        """
        if self.blocked or self._game.status is not GameStatus.PLAYING:
            return False
        self._paused_at = self._clock()
        self.autosave(force=True)
        return True

    def resume(self) -> bool:
        """Start the game clock again, leaving the paused time out of play.

        Returns:
            True when the game was paused.
        """
        paused_at = self._paused_at
        if paused_at is None:
            return False
        self._paused_at = None
        self._game.resume_clock(paused_at, self._clock())
        return True

    def toggle_pause(self) -> bool:
        """Pause, or resume when paused.

        Returns:
            True when the game is paused afterwards.
        """
        if not self.resume():
            self.pause()
        return self.paused

    def _now(self) -> float:
        # The game clock's reading: it stands still while paused.
        return self._clock() if self._paused_at is None else self._paused_at

    @property
    def course(self) -> str | None:
        """Name the drill, ladder rung or custom board being played, if any.

        Returns:
            For example ``Subset drill``, ``Custom: Spiral``,
            ``Beginner, no chording`` or ``Expert, hex``; None for a
            level game.
        """
        mode = self.stats.mode
        if mode is not None and mode.kind is ModeKind.NOCHORD:
            return f"{mode.name.title()}, no chording"
        if mode is not None and mode.kind is ModeKind.HEX:
            return f"{mode.name.title()}, hex"
        if isinstance(self.training, Drill):
            return self.training.label
        if isinstance(self.training, VerifiedBoard):
            return f"Custom: {self.training.board.name}"
        index = None if mode is None else rung_of(mode)
        return None if index is None else RUNGS[index].label

    @property
    def chording(self) -> bool:
        """Return whether the current game allows chording.

        Returns:
            False for a level game played without chording.
        """
        mode = self.stats.mode
        return mode is None or mode.kind is not ModeKind.NOCHORD

    def set_no_chord(self, on: bool) -> bool:
        """Turn chording off or on for level games, and start one.

        Like choosing a level, it leaves training and starts a game at
        the current level, now with or without chording.

        Args:
            on: True to play level games without chording.

        Returns:
            True when a game was started; nothing changes while busy.
        """
        if self.busy:
            return False
        self.no_chord = on
        self.hex = self.hex and not on
        return self.new_game(self.level)

    def set_hex(self, on: bool) -> bool:
        """Play level games on hex boards or square ones, and start one.

        Like choosing a level, it leaves training and starts a game at
        the current level. Hex games keep chording, so turning hex on
        turns no chording off.

        Args:
            on: True to play level games on hex boards.

        Returns:
            True when a game was started; nothing changes while busy.
        """
        if self.busy:
            return False
        self.hex = on
        self.no_chord = self.no_chord and not on
        return self.new_game(self.level)

    def new_game(self, level: Level | None = None) -> bool:
        """Start a fresh game with a new seed, unless busy.

        With no level it plays what the last game was: the same level,
        the same drill, the ladder's current rung or the same custom
        board. A level leaves training.

        Args:
            level: Difficulty level; the current game's kind if omitted.

        Returns:
            True when a game was started.
        """
        if level is not None and not self.busy:
            self.level, self.training = level, None
        return self._begin("")

    def start_drill(self, rule: Rule) -> bool:
        """Start a drill: small boards that need one rule several times.

        Args:
            rule: The rule to practice.

        Returns:
            True when a game was started.
        """
        if self.busy:
            return False
        self.training = drill = DRILLS[rule]
        return self._begin(_drill_intro(drill))

    def start_recommended(self) -> bool:
        """Start the drill for the rule missed most often lately.

        Returns:
            True when a game was started; False when busy or there is no
            recommendation yet (the player is told).
        """
        if self.busy:
            return False
        drill = recommended(self.stats.history.records())
        if drill is None:
            self._say(NO_RECOMMENDATION)
            return False
        self.training = drill
        intro = f"Recommended for you: the rule you miss most is {drill.rule.value}.\n"
        return self._begin(intro + _drill_intro(drill))

    def start_custom(self, verified: VerifiedBoard) -> bool:
        """Play a no-guess board from the editor as a custom game.

        Its games are recorded under ``custom:<name>``, outside the
        statistics. New Game plays it again.

        Args:
            verified: The board and its checked proof.

        Returns:
            True when a game was started.
        """
        if self.busy:
            return False
        self.training = verified
        board = verified.board
        count = len(board.mines)
        mines = f"{count} mine" if count == 1 else f"{count} mines"
        return self._begin(
            f"Custom board {board.name}: {board.width} by {board.height} with "
            f"{mines}. {START_HERE} New Game plays it again."
        )

    def start_ladder(self) -> bool:
        """Climb the ladder from the rung you are on.

        Returns:
            True when a game was started.
        """
        if self.busy:
            return False
        self.training = LADDER
        return self._begin(
            "The ladder: a win moves you up a rung, two losses in a row "
            "move you down one."
        )

    def _leave(self) -> list[str]:
        # The game being left is recorded first, so a ladder move it
        # causes decides the next rung; returns what to say about it.
        lines = []
        climb = None
        if self.stats.abandon(self._now()) is not None:
            climb = self.stats.last_climb
        if climb is not None:
            lines.append(climb.describe())
        return lines

    def _begin(self, intro: str) -> bool:
        if self.busy:
            return False
        lines = self._leave()
        self.seed = self._seeds()
        game, mode = self._next_game()
        self._install(game, None if mode else self.level, mode=mode)
        if self.training == LADDER:
            lines.append(str(self.course))
        if intro:
            lines.append(intro)
        if lines:
            self._say("\n".join(lines))
        return True

    def ask_why_not(self) -> bool:
        """Get ready to answer "why not?" for the next cell picked.

        Returns:
            True when the next pick will be answered; False when busy or
            before the first click (the player is told).
        """
        if self.blocked:
            return False
        if self._game.generated is None:
            self._say(NO_BOARD_YET)
            return False
        self.asking = True
        self._say(ASK_WHY_NOT)
        return True

    def why_not(self, cell: int) -> tuple[WhyNot, KnowledgeState] | None:
        """Answer "why not?" for a cell of the player's view.

        Asking while the game is in progress marks it assisted: the
        answer can say that the cell is decided.

        Args:
            cell: The cell asked about.

        Returns:
            The answer and the view it was worked out for; None when
            busy or before the first click.
        """
        self.asking = False
        game = self._game
        if self.blocked or game.generated is None:
            return None
        if game.status is GameStatus.PLAYING:
            self.stats.mark_assisted(AssistKind.WHY_NOT)
        state = game.knowledge()
        return why_not(state, cell), state

    def open_cell(self, cell: int, where: tuple[float, float] | None = None) -> bool:
        """Reveal a cell, or chord it when it is an opened number.

        The first click generates the board as background work. A losing
        click that looks like a misclick is kept in ``misclick``, and the
        loss waits for ``answer_misclick`` before it is recorded.

        Args:
            cell: Cell id.
            where: Where in the cell a mouse click landed, each
                coordinate from 0 to 1; None for the keyboard.

        Returns:
            False when ignored because the session is busy or paused.
        """
        if self.blocked:
            return False
        now = self._clock()
        game = self._game
        start = game.start_cell
        if start is not None and cell != start:
            self._say(START_HERE)
            return False
        if cell in game.revealed:
            if not self.chording:
                self._say(NO_CHORDING)
                return False
            game.chord(cell, now)
            self._judge_loss(cell, frozenset())
        elif game.status is GameStatus.READY:
            # Errors (generation failing) surface when ``poll`` finishes.
            self._submit(partial(game.reveal, cell, now), GENERATING, Future.result)
        else:
            safe = self._edge_safe(cell, where)
            game.reveal(cell, now)
            self._judge_loss(cell, safe)
        return True

    def _edge_safe(
        self, cell: int, where: tuple[float, float] | None
    ) -> frozenset[int]:
        # The proven-safe neighbors a click about to hit a mine may have
        # been meant for, from the view before the click.
        game = self._game
        board = game.board
        if where is None or board is None or not board.is_mine(cell):
            return frozenset()
        near = edge_neighbors(game.grid, cell, where) - game.revealed.keys()
        return near & self._proven_safe() if near else frozenset()

    def _judge_loss(self, cell: int, safe: frozenset[int]) -> None:
        game = self._game
        if game.status is not GameStatus.LOST or self.stats.recorded:
            return
        moves = game.moves
        gap = moves[-1].at - moves[-2].at if len(moves) > 1 else None
        self.misclick = Misclick.find(game.grid, cell, safe, gap)

    def answer_misclick(self, misclick: bool) -> None:
        """Record the loss waiting on the misclick question.

        Args:
            misclick: The player's answer: True keeps the loss as a
                misclick, so its losing move is not judged.
        """
        if self.misclick is None:
            return
        self.misclick = None
        if misclick:
            self.stats.mark_misclick()
        self.update()
        if misclick:
            self._say(MISCLICK_NOTED)

    def flag_cell(self, cell: int) -> bool:
        """Toggle a flag, unless busy.

        Args:
            cell: Cell id.

        Returns:
            False when ignored because the session is busy or paused.
        """
        if self.blocked:
            return False
        self._game.toggle_flag(cell, self._clock())
        return True

    def mark_cell(self, cell: int) -> bool:
        """Cycle a cell through safe mark, note and hidden, unless busy.

        Args:
            cell: Cell id.

        Returns:
            False when ignored because the session is busy or paused.
        """
        if self.blocked:
            return False
        self._game.cycle_mark(cell, self._clock())
        return True

    def cycle_cell(self, cell: int) -> bool:
        """Step a cell through hidden, flag, safe mark, unless busy.

        Args:
            cell: Cell id.

        Returns:
            False when ignored because the session is busy or paused.
        """
        if self.blocked:
            return False
        self._game.cycle(cell, self._clock())
        return True

    @property
    def can_undo(self) -> bool:
        """Return whether the losing move can be taken back now.

        Returns:
            True after a loss whose move is recorded, unless busy.
        """
        return not self.busy and self._game.can_undo

    def undo(self) -> bool:
        """Take back the losing move, to practice from just before it.

        The loss is recorded first, so it stays in the statistics. The
        game counts as assisted and nothing more is recorded for it.

        Returns:
            True when the move was undone.
        """
        if not self.can_undo:
            return False
        # The loss is recorded first, so a pending misclick question ends.
        self.answer_misclick(False)
        self.update()
        self.stats.mark_assisted(AssistKind.UNDO)
        self._game.undo(self._clock())
        # The next position can open as many cells as an earlier one.
        self._odds = None
        self._ladder = None
        self._safe = None
        self._say(UNDONE)
        return True

    def poll(self) -> bool:
        """Finish background work if it is done.

        Returns:
            True when work finished on this call.
        """
        pending = self._pending
        if pending is None or not pending.done():
            return False
        self._pending = None
        self._pending_done(pending)
        return True

    def update(self) -> None:
        """Record the game if it just ended, noting a new best time.

        A loss waiting on the misclick question is not recorded yet.
        """
        if self.misclick is not None:
            return
        record = self.stats.update(self._clock())
        comparison = self.stats.last_comparison
        if record is not None and comparison is not None:
            last = self.stats.last_record
            assert last is not None  # a record was just made
            extras = [describe_efficiency(last.summary)]
            expected = self.stats.records.last_expected
            if expected is not None:
                extras.append(describe_expected(last.seconds, expected))
            self.notice = f"  {describe_comparison(comparison)}"
            self.notice += "".join(f"; {extra}" for extra in extras if extra)
        if record is not None:
            self._announce_climb()
            beaten = describe_records(self.stats.last_records)
            if beaten:
                self._say(beaten)
        self.autosave()

    def autosave(self, force: bool = False) -> None:
        """Keep the autosave in step with the game.

        A game in progress that is not recorded yet is written after each
        move (or whenever ``force`` is set); once it has been recorded the
        file is removed. Nothing is written while background work is
        pending or while an earlier run's game is still on offer. A
        failure is told once and otherwise ignored.

        Args:
            force: Write even when no move was played since the last
                write, to bring the time played up to date.
        """
        path = self._autosave
        game = self._game
        if path is None or self.busy or self._offer is not None:
            return
        if game.status is GameStatus.PLAYING and not self.stats.recorded:
            key = (game, len(game.moves))
            if key == self._autosaved and not force:
                return
            try:
                write_autosave(
                    path, game, self._now(), self.stats.mode, self.stats.assists
                )
            except OSError as error:
                if not self._autosave_failed:
                    self._say(AUTOSAVE_FAILED.format(error=error))
                self._autosave_failed = True
                return
            self._autosaved = key
        elif self._autosaved is not None and self._autosaved[0] is game:
            self._drop_autosave()

    def _drop_autosave(self) -> None:
        assert self._autosave is not None  # only set after a write
        discard_autosave(self._autosave)
        self._autosaved = None

    def saved_game(self) -> Autosave | None:
        """Read the game an earlier run left unfinished, to offer it.

        Until it is resumed or declined nothing is autosaved, so the file
        is not overwritten. An unreadable file is removed (the player is
        told).

        Returns:
            The game on offer, or None when there is none.
        """
        path = self._autosave
        if path is None:
            return None
        try:
            self._offer = read_autosave(path)
        except SaveError:
            discard_autosave(path)
            self._say(AUTOSAVE_UNREADABLE)
            return None
        return self._offer

    def resume_saved(self) -> bool:
        """Resume the game on offer, as background work.

        Its board is regenerated and verified. It goes on as the same
        game: the same mode, its assists, and not marked as loaded. If it
        no longer verifies, it is recorded as abandoned.

        Returns:
            True when resuming started; False when busy or nothing is on
            offer.
        """
        offer = self._offer
        if offer is None or self.busy:
            return False
        started = self._clock()
        self._submit(
            partial(loads, offer.save, started, self.generator),
            LOADING,
            partial(self._resumed, offer, started),
        )
        return True

    def decline_saved(self) -> bool:
        """Record the game on offer as abandoned and remove its autosave.

        Returns:
            False when nothing is on offer or the session is busy.
        """
        offer = self._offer
        if offer is None or self.busy:
            return False
        self._abandon_offer(offer)
        return True

    def _abandon_offer(self, offer: Autosave) -> None:
        self._offer = None
        recorded = self.stats.record_abandoned(
            mode=offer.mode,
            seconds=offer.seconds,
            assists=offer.assists,
            board=offer.board,
            moves=offer.moves,
        )
        if recorded is not None:
            self._announce_climb()
        assert self._autosave is not None  # an offer comes from the file
        discard_autosave(self._autosave)

    def _resumed(self, offer: Autosave, started: float, future: Future[Any]) -> None:
        try:
            game = future.result()
        except SaveError as error:
            self._say(f"The autosaved game could not be resumed: {error}")
            self._abandon_offer(offer)
            return
        assert isinstance(game, Game)
        self._offer = None
        # Regenerating the board took time; it does not count as play.
        game.resume_clock(started, self._clock())
        level = offer.level
        if level is not None:
            self.level, self.training = level, None
            self.no_chord = offer.no_chord
            self.hex = offer.hex
        elif offer.drill is not None:
            self.training = offer.drill
        elif game.custom is not None:
            self.training = game.custom
        else:
            # A rung, or a board that is not recorded, which only a load
            # gives.
            self.training = None if offer.mode is None else LADDER
        plain = level is not None and not offer.no_chord and not offer.hex
        mode = None if plain else offer.mode
        if mode is not None:
            level = None
        self._install(game, level, mode=mode, assists=offer.assists)
        self._autosaved = (game, len(game.moves))
        self._say(RESUMED)

    def _announce_climb(self) -> None:
        climb = self.stats.last_climb
        if climb is not None:
            self._say(climb.describe())

    def ghost(self) -> Ghost | None:
        """Compare the game in progress with the best run of its level.

        It uses only the game clock and how many cells are open, never
        where the mines are, so showing it is not an assist.

        Returns:
            Both shares of safe cells and the text for the strip; None
            when the game is not in progress, is not recorded or has no
            best to race.
        """
        game = self._game
        mode = self.stats.mode
        generated = game.generated
        if self.busy or mode is None or game.status is not GameStatus.PLAYING:
            return None
        best = self.stats.bests.get(mode.key)
        assert generated is not None  # a game in progress has its board
        if best is None:
            return None
        safe = game.grid.width * game.grid.height - len(generated.board.mines)
        return ghost_state(best, len(game.revealed), safe, game.elapsed(self._now()))

    def status_text(self) -> str:
        """Return the status line, or what the session is busy with.

        The timer in it stops while background work is pending.

        Returns:
            Counters, timer, status message and any notice.
        """
        if self.busy:
            return self._busy_message
        if self._paused_at is not None:
            return status_line(self._game, self._paused_at) + PAUSED
        odds = self.probabilities()
        unavailable = odds is not None and odds.status is not ProbabilityStatus.EXACT
        note = ODDS_UNAVAILABLE if unavailable else ""
        return status_line(self._game, self._clock()) + note + self.notice

    # Assists.

    def would_mark_assisted(self, before_start: bool = False) -> bool:
        """Report whether an assist used now would first mark the game.

        The UI asks before such an assist, unless the player turned the
        question off. A game already marked (a loaded game, or one that
        used an assist or an undo) is not asked about again, and nor is
        a finished game, whose record is already written.

        Args:
            before_start: The assist keeps working once turned on (the
                probability overlay and the two checks), so turning it
                on before the first click also marks the game.

        Returns:
            True when the game is in progress (or, with
            ``before_start``, not started yet), not marked assisted yet,
            and the session is neither busy nor paused.
        """
        if self.blocked or self.stats.assisted:
            return False
        status = self._game.status
        return status is GameStatus.PLAYING or (
            before_start and status is GameStatus.READY
        )

    def hint(self) -> Hint | None:
        """Tell the player about the next deduction, a step at a time.

        Asking again for the same position gives more: first the region
        to look at, then the rule and its clues, then the whole
        explanation. Each level marks the game with its own assist. Any
        move or undo, or a new game, starts the ladder again.

        Returns:
            The hint, or None when busy or paused. ``hint_highlight``
            holds what to outline for the level given.
        """
        if self.blocked:
            return None
        game = self._game
        level = HintLevel.CELL
        position = (game, len(game.moves))
        # A hint before the first click or after the end gives nothing
        # away about this game.
        if game.status is GameStatus.PLAYING:
            level = HintLevel.REGION
            if self._ladder is not None and self._ladder[0] == position:
                level = self._ladder[1].next
            self.stats.mark_assisted(level.kind)
        hint = game.hint()
        self.hint_highlight = None
        if hint.explanation is None:
            self._say("" if game.finished else NO_HINT)
            return hint
        self._ladder = (position, level)
        item = hint.explanation
        if level is HintLevel.REGION:
            self.hint_highlight = partial_highlight(item)
            self._say(describe_region(item, game.grid))
        elif level is HintLevel.RULE:
            self.hint_highlight = partial_highlight(item)
            self._say(describe_rule(item, game.grid))
        else:
            self.hint_highlight = item
            warning = ""
            if hint.wrong_flags:
                names = ", ".join(
                    cell_name(game.grid, c) for c in sorted(hint.wrong_flags)
                )
                warning = f"\nCareful: the flag on {names} is wrong."
            self._say(describe(item) + warning)
        return hint

    def needs_confirmation(self, cell: int) -> bool:
        """Report whether opening a cell must be confirmed first.

        True only in practice mode (``confirm_risky``) when the click
        would open a cell the player's view does not prove safe, by a
        reveal or a chord. Reporting it marks the game as assisted: the
        UI is about to ask. Before the first click there is nothing to
        check.

        Args:
            cell: Cell the player clicked.

        Returns:
            True when the UI must ask before calling ``open_cell``.
        """
        if not self.confirm_risky or self.blocked:
            return False
        game = self._game
        if not self.chording and cell in game.revealed:
            return False
        targets = open_targets(game, cell)
        if not targets:
            return False
        if targets <= self._proven_safe():
            return False
        self.stats.mark_assisted(AssistKind.SAFETY_CHECK)
        return True

    def _proven_safe(self) -> frozenset[int]:
        # The player's view only changes when cells open, so one run of
        # the solver serves every check until then.
        game = self._game
        key = (game, len(game.revealed))
        if self._safe is None or self._safe[0] != key:
            self._safe = (key, proven_safe(game))
        return self._safe[1]

    def flag_warnings(self) -> FlagWarnings | None:
        """Find the flags the opened numbers contradict, for the overlay.

        Looking marks the game as assisted, as the probability overlay
        does, whether or not anything is found.

        Returns:
            The warnings, or None when the check is off, the game is not
            in progress or the session is busy.
        """
        game = self._game
        if not self.flag_check or self.blocked or game.status is not GameStatus.PLAYING:
            return None
        self.stats.mark_assisted(AssistKind.FLAG_CHECK)
        return flag_warnings(game.grid, game.revealed, game.flags, self._proven_safe())

    def auto_step(self) -> Hint | None:
        """Play the next deduction and tell the player about it.

        Returns:
            The hint played (empty when none is left), or None when busy
            or the game is not in progress; auto-play stops on either.
        """
        if self.blocked or self._game.status is not GameStatus.PLAYING:
            return None
        self.stats.mark_assisted(AssistKind.AUTO_STEP)
        hint = self._game.auto_step(self._clock())
        if hint.explanation is not None:
            self._say(describe(hint.explanation))
        return hint

    def probabilities(self) -> ProbabilityResult | None:
        """Analyze the player's view for the probability overlay.

        Returns:
            Probability result, or None when the overlay is off, the game
            is not in progress or the session is busy.
        """
        game = self._game
        if not self.overlay or self.blocked or game.status is not GameStatus.PLAYING:
            return None
        self.stats.mark_assisted(AssistKind.PROBABILITIES)
        # The player's view only changes when cells open, so one analysis
        # serves every redraw until then.
        key = (game, len(game.revealed))
        if self._odds is None or self._odds[0] != key:
            self._odds = (key, self._engine.analyze(game.knowledge()))
        return self._odds[1]

    def proof(self) -> Proof | None:
        """Return the published proof to show, marking the game assisted.

        Before the first click there is none yet, and the player is told.

        Returns:
            The proof, or None when busy, paused or before the first click.
        """
        if self.blocked:
            return None
        generated = self._game.generated
        if generated is None:
            self._say(NO_BOARD_YET)
            return None
        self.stats.mark_assisted(AssistKind.PROOF)
        return generated.proof

    @property
    def replay_ready(self) -> bool:
        """Return whether the current game can be replayed.

        Returns:
            True once the game is over, if its moves were recorded.
        """
        return self._game.finished and self._game.replayable

    def replay(self) -> Game | None:
        """Return the game to analyze, or tell the player why not.

        Replay is refused while the game is in progress, because the
        analysis would give away the solution. It does not mark the game
        assisted: by then it has been recorded.

        Returns:
            The finished game, or None when it cannot be replayed.
        """
        if not self._game.finished:
            self._say(REPLAY_TOO_EARLY)
            return None
        if not self._game.replayable:
            self._say(REPLAY_NO_MOVES)
            return None
        return self._game

    def save(self, path: Path | None) -> bool:
        """Save the game, telling the player about problems.

        Ignored while busy.

        Args:
            path: Destination file; None only checks that saving is
                possible.

        Returns:
            True when the game was written.
        """
        if self.busy:
            return False
        try:
            text = dumps(self._game, self._now())
        except SaveError as error:
            self._say(str(error))
            return False
        if path is None:
            return False
        try:
            path.write_text(text, encoding="utf-8")
        except OSError as error:
            self._say(f"Could not save: {error}")
            return False
        self._say(f"Saved to {path.name}.")
        return True

    def load(self, path: Path) -> bool:
        """Load a saved game as background work.

        Loading regenerates and verifies the board; the current game
        stays until that succeeds. A loaded game counts as assisted.

        Args:
            path: Save file.

        Returns:
            True when loading started; False when busy or the file could
            not be read.
        """
        if self.busy:
            return False
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            self._say(f"Could not open: {error}")
            return False
        started = self._clock()
        self._submit(
            partial(loads, text, started, self.generator),
            LOADING,
            partial(self._loaded, started),
        )
        return True

    def board_code(self) -> str | None:
        """Return the code of the board being played.

        Returns:
            The code, or None (with the reason said) before a generated
            board exists or when its seed has no code.
        """
        game = self._game
        if game.custom is not None:
            return layout_code(game.custom.board)
        if game.generated is None:
            self._say(NO_BOARD_YET)
            return None
        try:
            return request_code(game.generated.request)
        except CodeError as error:
            self._say(str(error))
            return None

    def open_code(
        self,
        text: str,
        keep: Callable[[CustomBoard], CustomBoard] = lambda board: board,
    ) -> bool:
        """Play the board a code names.

        A generated board's game starts at the code's first click and is
        recorded like a loaded save: assisted, under its level when it is
        one. A board from the editor is checked on a background thread
        and played as a custom game.

        Args:
            text: The code, as pasted.
            keep: Saves a board from the editor among the player's boards
                and returns it as saved (perhaps under another name).

        Returns:
            True when the game started or its check began; False when
            busy or the text is not a code.
        """
        if self.busy:
            return False
        try:
            target = read_code(text)
        except CodeError as error:
            self._say(str(error))
            return False
        if isinstance(target, CustomBoard):
            self._submit(
                partial(verify, target), LOADING, partial(self._code_checked, keep)
            )
            return True
        lines = self._leave()
        level = level_for(target)
        self.training = None
        self.level = level or self.level
        self._follow_shape(target.hex)
        mode = None if level is None else self._level_mode(level)
        game = Game.for_request(target, self.generator)
        self._install(game, None if mode else level, loaded=True, mode=mode)
        lines.append(f"Board code opened. {START_HERE} It counts as assisted.")
        self._say("\n".join(lines))
        return True

    def _code_checked(
        self, keep: Callable[[CustomBoard], CustomBoard], future: Future[Any]
    ) -> None:
        try:
            verified = future.result()
        except NotNoGuessError:
            self._say("This code's board needs a guess, so it cannot be played.")
            return
        assert isinstance(verified, VerifiedBoard)
        try:
            board = keep(verified.board)
        except OSError as error:
            self._say(f"The board could not be saved: {error}")
            return
        self.start_custom(VerifiedBoard(board, verified.generated))

    def close(self) -> None:
        """Bring the autosave up to date, then cancel background work.

        The generator's workers are shut down too.
        """
        self.answer_misclick(False)
        self.autosave(force=True)
        self.skills.close()
        self._executor.shutdown(wait=False, cancel_futures=True)
        self.generator.close()

    def _next_game(self) -> tuple[Game, Mode | None]:
        # The next game of the current kind, and its mode for training.
        training = self.training
        if training is None:
            if self.hex:
                preset = HEX_PRESETS[self.level]
                game = Game.for_preset(preset, seed=self.seed, generator=self.generator)
            else:
                game = Game.for_level(
                    self.level, seed=self.seed, generator=self.generator
                )
            return game, self._level_mode(self.level)
        if isinstance(training, VerifiedBoard):
            return Game.for_custom(training), training.board.mode
        target = (
            training if isinstance(training, Drill) else self.stats.ladder.state.current
        )
        game = Game.for_preset(target.preset, seed=self.seed, generator=self.generator)
        return game, target.mode

    def _level_mode(self, level: Level) -> Mode | None:
        # The mode a level game is recorded under: its own (None), the
        # level on hex boards or the level without chording.
        if self.hex:
            return Mode.of_hex(level)
        return Mode.without_chords(level) if self.no_chord else None

    def _follow_shape(self, hex_board: bool) -> None:
        # A loaded game, or one from a code, sets the board shape later
        # level games are played on; hex games keep chording.
        self.hex = hex_board
        self.no_chord = self.no_chord and not hex_board

    def _install(
        self,
        game: Game,
        level: Level | None,
        loaded: bool = False,
        mode: Mode | None = None,
        assists: frozenset[AssistKind] = frozenset(),
    ) -> None:
        # ``level`` and ``mode`` are both None for boards that are not
        # recorded (a loaded drill or rung). The game being left was recorded (or
        # was not worth recording), so its autosave goes.
        # A loss still waiting on the misclick question is recorded first.
        self.answer_misclick(False)
        now = self._now()
        self._paused_at = None
        self.stats.start(
            game, level, assisted=loaded, now=now, mode=mode, assists=assists
        )
        if self._autosaved is not None:
            self._drop_autosave()
        self.notice = ""
        self._game = game

    def _submit(
        self,
        work: Callable[[], Any],
        message: str,
        done: Callable[[Future[Any]], None],
    ) -> None:
        self._pending = self._executor.submit(work)
        self._pending_done = done
        self._busy_message = message

    def _loaded(self, started: float, future: Future[Any]) -> None:
        try:
            game = future.result()
        except SaveError as error:
            self._say(str(error))
            return
        assert isinstance(game, Game) and game.generated is not None
        # Regenerating the board took time; it does not count as play.
        game.resume_clock(started, self._clock())
        if game.custom is not None:
            # A custom board's game is recorded under its own mode.
            self.training = game.custom
            mode = game.custom.board.mode
            self._install(game, None, loaded=True, mode=mode)
        else:
            level = level_for(game.generated.request)
            self.level = level or self.level
            self.training = None
            self._follow_shape(game.grid.hex)
            shaped = None if level is None else self._level_mode(level)
            if shaped is not None:
                level = None
            self._install(game, level, loaded=True, mode=shaped)
        self._say("Game loaded.")


def _drill_intro(drill: Drill) -> str:
    preset = drill.preset
    difficulty = preset.difficulty
    times = difficulty.min_focus_steps
    count = "once" if times == 1 else f"{times} times"
    return (
        f"{drill.label}: {preset.width} by {preset.height} boards with "
        f"{preset.mines} mines, each needing {drill.rule.value} at least "
        f"{count}. New Game deals another."
    )
