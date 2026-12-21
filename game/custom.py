"""Custom boards from the board editor: the layout, its check and the library.

A custom board is a layout chosen by hand: a size, the mines and the first
click. ``check`` runs the Python ``Solver`` (every tier) from the first
click. When it decides every cell, the board is no-guess: its proof is
checked by the independent ``ProofChecker`` and it can be played as a
custom game (``VerifiedBoard``). Otherwise the verdict says where the
solver stops: the cells it opened, and the undecided cells beside them.

The first click must be safe. It is an opening (``OpeningPolicy.OPENING``)
when its clue is 0, and a plain safe cell otherwise, so the proof checker
holds the board to what its first click really is.

Saved boards live in ``boards.json`` beside the statistics, keyed by name.
A custom game is recorded under the mode ``custom:<name>``, with its own
bests and charts, outside the main statistics.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from board import Board, Grid, OpeningPolicy
from generator import Difficulty, GeneratedBoard, GenerationRequest, GenerationStats
from proof import ProofChecker
from solver import RULE_TIERS, KnowledgeState, Oracle, Proof, Rule, Solver, Tier

from .files import write_atomic
from .history import Mode, ModeKind

__all__ = [
    "BOARDS_VERSION",
    "CUSTOM_DIFFICULTY",
    "MAX_SIDE",
    "MIN_SIDE",
    "NAME_LIMIT",
    "BoardLibrary",
    "CustomBoard",
    "NotNoGuessError",
    "Verdict",
    "VerifiedBoard",
    "boards_path",
    "check",
    "check_name",
    "verify",
]

MIN_SIDE: Final = 2
MAX_SIDE: Final = 50
NAME_LIMIT: Final = 40
BOARDS_VERSION: Final = 1
# The proof of a custom board may use every rule; the solver still takes
# the lowest tier that decides something, so the ceiling changes nothing.
CUSTOM_DIFFICULTY: Final = Difficulty(Tier.T3)
_RULE_ORDER: Final = {rule: index for index, rule in enumerate(Rule)}


class NotNoGuessError(ValueError):
    """Raised when a board needs a guess, so it cannot be played."""


def check_name(name: str) -> None:
    """Check that a board's name is usable.

    Args:
        name: The name.

    Raises:
        ValueError: It is empty, has spaces around it, is too long or
            holds line breaks or tabs; the message is for the player.
    """
    if not name or name != name.strip():
        raise ValueError("Give the board a name.")
    if len(name) > NAME_LIMIT:
        raise ValueError(f"A board's name has at most {NAME_LIMIT} characters.")
    if not name.isprintable():
        raise ValueError("A board's name cannot hold line breaks or tabs.")


@dataclass(frozen=True, slots=True)
class CustomBoard:
    """A layout chosen in the editor.

    Attributes:
        name: What the board is saved and recorded as.
        width: Columns.
        height: Rows.
        mines: The mines' cells.
        first_click: The cell the game starts from; never a mine.
    """

    name: str
    width: int
    height: int
    mines: frozenset[int]
    first_click: int

    def __post_init__(self) -> None:
        """Check the name, the size, the mines and the first click.

        Raises:
            ValueError: Any of them is not usable, with a message for the
                player.
        """
        check_name(self.name)
        for side in (self.width, self.height):
            if not MIN_SIDE <= side <= MAX_SIDE:
                raise ValueError(
                    f"A side has {MIN_SIDE} to {MAX_SIDE} cells, not {side}."
                )
        size = self.width * self.height
        if any(not 0 <= cell < size for cell in self.mines):
            raise ValueError("A mine is off the board.")
        if not 0 <= self.first_click < size:
            raise ValueError("The first click is off the board.")
        if self.first_click in self.mines:
            raise ValueError("The first click cannot be a mine.")

    @property
    def grid(self) -> Grid:
        """Return the board's geometry.

        Returns:
            Grid.
        """
        return Grid(self.width, self.height)

    @property
    def board(self) -> Board:
        """Return the layout as a board.

        Returns:
            Board.
        """
        return Board(self.grid, self.mines)

    @property
    def policy(self) -> OpeningPolicy:
        """Return what the first click guarantees.

        Returns:
            ``OPENING`` when its clue is 0, otherwise ``SAFE_CELL``.
        """
        if self.board.clue(self.first_click) == 0:
            return OpeningPolicy.OPENING
        return OpeningPolicy.SAFE_CELL

    @property
    def mode(self) -> Mode:
        """Return the mode its games are recorded under.

        Returns:
            ``custom:<name>``.
        """
        return Mode(ModeKind.CUSTOM, self.name)

    def request(self) -> GenerationRequest:
        """Describe the board as a request, for code that reads one.

        Returns:
            The size, mine count, first click and policy, with the
            difficulty of every custom board; the seed means nothing.
        """
        return GenerationRequest(
            self.width,
            self.height,
            len(self.mines),
            self.first_click,
            CUSTOM_DIFFICULTY,
            policy=self.policy,
        )

    def renamed(self, name: str) -> CustomBoard:
        """Return the same layout under another name.

        Args:
            name: The new name.

        Returns:
            The board.

        Raises:
            ValueError: The name is not usable.
        """
        return CustomBoard(name, self.width, self.height, self.mines, self.first_click)

    def to_json(self) -> dict[str, Any]:
        """Write the board as JSON data.

        Returns:
            Name, size, the sorted mines and the first click.
        """
        return {
            "name": self.name,
            "width": self.width,
            "height": self.height,
            "mines": sorted(self.mines),
            "first_click": self.first_click,
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> CustomBoard:
        """Read a board written by ``to_json``.

        Args:
            data: JSON data.

        Returns:
            The board.

        Raises:
            KeyError: A field is missing.
            TypeError: A field has the wrong type.
            ValueError: The board is not usable.
        """
        values = (data["width"], data["height"], data["first_click"], *data["mines"])
        if not isinstance(data["name"], str) or not all(
            type(value) is int for value in values
        ):
            raise TypeError("A board has a text name and whole-number cells")
        return cls(
            data["name"],
            data["width"],
            data["height"],
            frozenset(data["mines"]),
            data["first_click"],
        )


@dataclass(frozen=True, slots=True)
class VerifiedBoard:
    """A no-guess custom board with its checked proof, ready to play."""

    board: CustomBoard
    generated: GeneratedBoard


@dataclass(frozen=True, slots=True)
class Verdict:
    """What the solver makes of a custom board.

    Attributes:
        board: The board checked.
        proof: The steps the solver found, from the first click.
        state: Where it stopped: everything decided for a no-guess board.
        verified: The playable board when it is no-guess, else None.
    """

    board: CustomBoard
    proof: Proof
    state: KnowledgeState
    verified: VerifiedBoard | None

    @property
    def no_guess(self) -> bool:
        """Return whether the solver decides every cell.

        Returns:
            True when the board can be played without a guess.
        """
        return self.verified is not None

    @property
    def hardest(self) -> Rule | None:
        """Name the highest rule the proof uses.

        The solver takes the lowest tier that decides something, so every
        rule in the proof was needed; among a tier's rules, the later one
        in ``Rule`` counts as higher.

        Returns:
            The rule, or None when the first click decides everything.
        """
        rules = {step.rule for step in self.proof.steps}
        if not rules:
            return None
        return max(rules, key=lambda rule: (RULE_TIERS[rule], _RULE_ORDER[rule]))

    @property
    def opened(self) -> frozenset[int]:
        """Return the cells the solver opened.

        Returns:
            Opened cells.
        """
        return frozenset(self.state.revealed)

    @property
    def stuck(self) -> frozenset[int]:
        """Return the undecided cells beside the opened ones.

        Returns:
            Where the solver stops; empty for a no-guess board.
        """
        grid = self.state.grid
        unknown = self.state.unknown
        opened = self.state.revealed
        return frozenset(
            cell
            for cell in unknown
            if any(other in opened for other in grid.neighbors(cell))
        )

    @property
    def unreached(self) -> frozenset[int]:
        """Return the undecided cells no opened cell touches.

        Returns:
            Cells beyond where the solver stops.
        """
        return frozenset(self.state.unknown) - self.stuck

    def describe(self) -> str:
        """Say what the check found, for the editor.

        Returns:
            The verdict in a sentence or two.
        """
        steps = len(self.proof.steps)
        noun = "step" if steps == 1 else "steps"
        hardest = self.hardest
        if self.no_guess:
            if hardest is None:
                return "No-guess: the first click opens the whole board."
            tier = int(RULE_TIERS[hardest])
            return (
                f"No-guess. The highest rule it needs is {hardest.value} "
                f"(tier {tier}); the proof has {steps} {noun}."
            )
        # The mine count decides a last cell, so at least two are left.
        undecided = len(self.state.unknown)
        beyond = "; it never reaches the shaded ones." if self.unreached else "."
        return (
            f"Not no-guess: the solver gets stuck after {steps} {noun}, with "
            f"{undecided} cells undecided. It stops at the outlined cells{beyond}"
        )


def check(board: CustomBoard, checker: ProofChecker | None = None) -> Verdict:
    """Solve a custom board from its first click.

    Args:
        board: The board.
        checker: Checks the proof of a no-guess board; a new one if
            omitted.

    Returns:
        The verdict.
    """
    started = time.perf_counter()
    layout = board.board
    oracle = Oracle(layout)
    result = Solver(Tier.T3).solve(oracle.start(board.first_click), oracle)
    proof = Proof(board.first_click, result.steps)
    verified = None
    if result.solved:
        (checker or ProofChecker()).check(layout, proof, board.policy)
        stats = GenerationStats(
            repairs=0,
            reseeds=0,
            solves=1,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
        )
        generated = GeneratedBoard(
            board.request(), layout, proof, result.available, stats
        )
        verified = VerifiedBoard(board, generated)
    return Verdict(board, proof, result.state, verified)


def verify(board: CustomBoard) -> VerifiedBoard:
    """Check a board that must be no-guess, such as a saved game's.

    Args:
        board: The board.

    Returns:
        The playable board.

    Raises:
        NotNoGuessError: The solver gets stuck on it.
    """
    verified = check(board).verified
    if verified is None:
        raise NotNoGuessError(f"The board {board.name!r} needs a guess")
    return verified


def boards_path(stats_path: Path) -> Path:
    """Return where saved boards are kept for a statistics file.

    Args:
        stats_path: The statistics file (``MS5_STATS`` moves it).

    Returns:
        ``boards.json`` next to it.
    """
    return stats_path.parent / "boards.json"


class BoardLibrary:
    """The saved custom boards, by name, written whenever they change."""

    def __init__(self, path: Path) -> None:
        """Load the boards; a missing, unreadable or other-version file gives none.

        Args:
            path: The boards file.
        """
        self.path = path
        self._boards: dict[str, CustomBoard] = _load(path)

    @property
    def names(self) -> list[str]:
        """List the saved boards' names, sorted without regard to case.

        Returns:
            Names.
        """
        return sorted(self._boards, key=lambda name: (name.casefold(), name))

    def get(self, name: str) -> CustomBoard | None:
        """Look a board up by name.

        Args:
            name: The board's name.

        Returns:
            The board, or None when there is none by that name.
        """
        return self._boards.get(name)

    def put(self, board: CustomBoard) -> None:
        """Save a board, replacing any board of the same name.

        Args:
            board: The board.

        Raises:
            OSError: The file could not be written; nothing changes.
        """
        self._write({**self._boards, board.name: board})

    def keep(self, board: CustomBoard) -> CustomBoard:
        """Save a board unless it is already saved, without replacing another.

        A board saved under the same name with the same layout is kept as
        it is. A name another layout holds gets a number, "Name (2)" and
        so on, shortened to fit.

        Args:
            board: The board, such as one from a board code.

        Returns:
            The board as saved, perhaps under another name.

        Raises:
            OSError: The file could not be written; nothing changes.
        """
        name = board.name
        number = 1
        while (held := self._boards.get(name)) is not None:
            if held == board.renamed(name):
                return held
            number += 1
            suffix = f" ({number})"
            name = board.name[: NAME_LIMIT - len(suffix)].rstrip() + suffix
        kept = board.renamed(name)
        self.put(kept)
        return kept

    def remove(self, name: str) -> bool:
        """Delete a saved board.

        Args:
            name: The board's name.

        Returns:
            False when there was no board by that name.

        Raises:
            OSError: The file could not be written; nothing changes.
        """
        if name not in self._boards:
            return False
        self._write({k: v for k, v in self._boards.items() if k != name})
        return True

    def _write(self, boards: dict[str, CustomBoard]) -> None:
        data = {
            "version": BOARDS_VERSION,
            "boards": [boards[name].to_json() for name in sorted(boards)],
        }
        write_atomic(self.path, json.dumps(data, indent=1).encode("utf-8"))
        self._boards = boards


def _load(path: Path) -> dict[str, CustomBoard]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["version"] != BOARDS_VERSION:
            return {}
        return _by_name(CustomBoard.from_json(entry) for entry in data["boards"])
    except OSError, ValueError, KeyError, TypeError:
        return {}


def _by_name(boards: Iterable[CustomBoard]) -> dict[str, CustomBoard]:
    return {board.name: board for board in boards}
