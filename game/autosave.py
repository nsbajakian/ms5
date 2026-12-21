"""Autosave: the game in progress, kept so that quitting or a crash loses nothing.

The file, ``autosave.json`` next to the statistics, wraps the normal save
(``game.save``) with what makes a resumed game the same game: the mode it
is recorded under and the assists it has had. A resumed game is therefore
not marked as loaded, and it is recorded once, when it ends.

Only a game that is in progress and not yet recorded is autosaved. A game
that ends (or is undone into practice after a loss, which records the
loss) has its autosave removed. Declining to resume records the game as
abandoned straight from the file, without regenerating its board.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from generator import Level
from solver import Rule

from .assists import AssistKind
from .custom import check_name
from .files import write_atomic
from .game import Game
from .history import BoardRecord, Mode, ModeKind
from .moves import Move, move_from_json
from .save import SaveError, dumps
from .training import DRILLS, RUNGS, Drill, rung_of

__all__ = [
    "AUTOSAVE_VERSION",
    "Autosave",
    "autosave_path",
    "discard_autosave",
    "read_autosave",
    "write_autosave",
]

AUTOSAVE_VERSION = 1


@dataclass(frozen=True, slots=True)
class Autosave:
    """A game left unfinished by an earlier run.

    Attributes:
        save: The normal save's JSON text, for ``game.save.loads``.
        mode: The mode it is recorded under; None for a board that is
            not recorded (a loaded save of a drill or rung).
        assists: The assists it has had.
        seconds: Time played.
        opened: How many cells are open.
        board: The board for a full record; None when the save has no
            move history.
        moves: The moves for a full record; None with ``board``.
    """

    save: str
    mode: Mode | None
    assists: frozenset[AssistKind]
    seconds: float
    opened: int
    board: BoardRecord | None
    moves: tuple[Move, ...] | None

    @property
    def level(self) -> Level | None:
        """Return the preset level of a level game, on any board or rules.

        Returns:
            The level of a level, no-chording or hex game; None for any
            other game.
        """
        mode = self.mode
        return None if mode is None else mode.level

    @property
    def no_chord(self) -> bool:
        """Return whether the game is a level game played without chording.

        Returns:
            True for a ``nochord`` game.
        """
        return self.mode is not None and self.mode.kind is ModeKind.NOCHORD

    @property
    def hex(self) -> bool:
        """Return whether the game is a level game on a hex board.

        Returns:
            True for a ``hex`` game.
        """
        return self.mode is not None and self.mode.kind is ModeKind.HEX

    @property
    def drill(self) -> Drill | None:
        """Return the drill a drill game was dealt by.

        Returns:
            The drill, or None for any other game.
        """
        mode = self.mode
        if mode is None or mode.kind is not ModeKind.DRILL:
            return None
        return DRILLS[Rule(mode.name)]

    def describe(self) -> str:
        """Say what the game is, for the offer to resume it.

        Returns:
            For example ``An unfinished Intermediate game: 42 seconds,
            37 cells open.``
        """
        mode = self.mode
        if mode is None:
            name = "game that is not recorded"
        elif mode.kind is ModeKind.LEVEL:
            name = f"{mode.name.title()} game"
        elif mode.kind is ModeKind.DRILL:
            name = f"{mode.name} drill game"
        elif mode.kind is ModeKind.CUSTOM:
            name = f"game of the custom board {mode.name}"
        elif mode.kind is ModeKind.NOCHORD:
            name = f"{mode.name.title()} game without chording"
        elif mode.kind is ModeKind.HEX:
            name = f"{mode.name.title()} game on a hex board"
        else:
            index = rung_of(mode)
            assert index is not None  # checked when read
            name = f"ladder game ({RUNGS[index].label})"
        seconds = int(self.seconds)
        unit = "second" if seconds == 1 else "seconds"
        cells = "cell" if self.opened == 1 else "cells"
        return f"An unfinished {name}: {seconds} {unit}, {self.opened} {cells} open."


def autosave_path(stats_path: Path) -> Path:
    """Return where the autosave is kept for a statistics file.

    Args:
        stats_path: The statistics file (``MS5_STATS`` moves it).

    Returns:
        ``autosave.json`` next to it.
    """
    return stats_path.parent / "autosave.json"


def write_autosave(
    path: Path,
    game: Game,
    now: float,
    mode: Mode | None,
    assists: Iterable[AssistKind],
) -> None:
    """Write the autosave atomically.

    Args:
        path: The autosave file.
        game: A started game.
        now: Current time on the game clock's scale.
        mode: The mode it is recorded under, None for a board that is
            not recorded.
        assists: The assists it has had.

    Raises:
        SaveError: The game has not started.
        OSError: The file could not be written; any old file is kept.
    """
    data = {
        "version": AUTOSAVE_VERSION,
        "mode": None if mode is None else mode.key,
        "assists": sorted(kind.value for kind in set(assists)),
        "save": json.loads(dumps(game, now)),
    }
    write_atomic(path, json.dumps(data, indent=1).encode("utf-8"))


def read_autosave(path: Path) -> Autosave | None:
    """Read the autosave, if there is one.

    The board is not regenerated here: ``game.save.loads`` does that
    when the game is resumed.

    Args:
        path: The autosave file.

    Returns:
        The unfinished game, or None when there is no file.

    Raises:
        SaveError: The file cannot be read or is not a valid autosave.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as error:
        raise SaveError(f"Unreadable autosave: {error}") from error
    try:
        return _parse(json.loads(text))
    except (KeyError, TypeError, ValueError) as error:
        if isinstance(error, SaveError):
            raise
        raise SaveError(f"Malformed autosave: {error}") from error


def _parse(data: dict[str, Any]) -> Autosave:
    if data["version"] != AUTOSAVE_VERSION:
        raise SaveError(f"Unsupported autosave version {data['version']}")
    save = data["save"]
    request = save["request"]
    size = int(request["width"]) * int(request["height"])
    moves = (
        tuple(move_from_json(m, size) for m in save["moves"])
        if "moves" in save
        else None
    )
    board = None
    if moves is not None:
        board = BoardRecord(
            int(request["width"]),
            int(request["height"]),
            tuple(int(cell) for cell in save["layout"]),
            int(request["first_click"]),
            request.get("hex", False) is True,
        )
    seconds = float(save["elapsed"])
    if not seconds >= 0:
        raise ValueError("elapsed must be a non-negative number")
    return Autosave(
        save=json.dumps(save),
        mode=_mode(data["mode"]),
        assists=frozenset(AssistKind(kind) for kind in data["assists"]),
        seconds=seconds,
        opened=len(save["revealed"]),
        board=board,
        moves=moves,
    )


def _mode(key: object) -> Mode | None:
    # A mode this version can play again: a level (with or without
    # chording), a drill, a rung or a custom board (whose layout is in
    # the save).
    if key is None:
        return None
    if not isinstance(key, str):
        raise TypeError("mode must be a string or null")
    kind, _, name = key.partition(":")
    mode = Mode(ModeKind(kind), name)
    # Each lookup raises ValueError or KeyError for a name it does not know.
    if mode.kind in (ModeKind.LEVEL, ModeKind.NOCHORD, ModeKind.HEX):
        Level(name)
    elif mode.kind is ModeKind.DRILL:
        DRILLS[Rule(name)]
    elif mode.kind is ModeKind.CUSTOM:
        check_name(name)
    elif rung_of(mode) is None:
        raise ValueError(f"No ladder rung {name}")
    return mode


def discard_autosave(path: Path) -> None:
    """Remove the autosave; a missing or stuck file is left as it is.

    Args:
        path: The autosave file.
    """
    with suppress(OSError):
        path.unlink(missing_ok=True)
