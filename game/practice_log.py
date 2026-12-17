"""The practice log: every attempt at a position, kept like the history.

Puzzles (find the move, the flash quiz, probability training, lessons
and reviews) are not games, so they stay out of the game history
and never touch the statistics, bests or the ladder. Each attempt is one
``Attempt``: which puzzle it was (``kind`` and ``key``), the position,
the cells picked and how they were graded. Later features read what they
need from the log; it keeps no other state.

Storage is a ``practice`` directory next to the history, with an
append-only ``current.jsonl`` and closed segments ``0001.jsonl.xz``,
``0002.jsonl.xz`` and so on, rolled every ``ROLL_SIZE`` attempts. Nothing
is pruned: an attempt is small. The reader skips a line that was cut
short, and an attempt that an interrupted roll left in two files is
returned once.
"""

from __future__ import annotations

import json
import lzma
import re
import uuid
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Any

from .files import write_atomic
from .positions import Position

ATTEMPT_VERSION = 1
ROLL_SIZE = 1000
CURRENT = "current.jsonl"
SEGMENT = re.compile(r"\d{4}\.jsonl\.xz")


class PuzzleKind(StrEnum):
    """What kind of puzzle an attempt was at."""

    FIND = "find"
    QUIZ = "quiz"
    PROBABILITY = "probability"
    LESSON = "lesson"


@dataclass(frozen=True, slots=True)
class Attempt:
    """One attempt at a puzzle.

    ``key`` names the puzzle, so attempts at the same one can be found
    again. ``picked`` are the cells the player chose; ``found``, ``missed``
    and ``wrong`` count how they were graded. ``ended`` is the wall-clock
    time (epoch seconds) and ``seconds`` the time taken. ``data`` holds
    what a kind of puzzle needs besides (it must be JSON-ready).
    """

    id: str
    kind: PuzzleKind
    key: str
    ended: float
    seconds: float
    position: Position
    picked: tuple[int, ...]
    found: int
    missed: int
    wrong: int
    data: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))

    @property
    def correct(self) -> bool:
        """Report whether nothing was missed or wrong.

        Returns:
            True for a clean attempt.
        """
        return not self.missed and not self.wrong

    @classmethod
    def new(
        cls,
        *,
        kind: PuzzleKind,
        key: str,
        ended: float,
        seconds: float,
        position: Position,
        picked: Iterable[int],
        found: int,
        missed: int,
        wrong: int,
        data: Mapping[str, Any] | None = None,
    ) -> Attempt:
        """Create an attempt with a new id.

        Args:
            kind: Kind of puzzle.
            key: The puzzle's key.
            ended: Wall-clock end time (epoch seconds).
            seconds: Time taken.
            position: The position shown.
            picked: Cells chosen, in order.
            found: Cells picked correctly.
            missed: Cells that should have been picked and were not.
            wrong: Cells picked wrongly.
            data: Extra results for the kind of puzzle.

        Returns:
            The attempt.
        """
        return cls(
            id=uuid.uuid4().hex,
            kind=kind,
            key=key,
            ended=ended,
            seconds=seconds,
            position=position,
            picked=tuple(picked),
            found=found,
            missed=missed,
            wrong=wrong,
            data=MappingProxyType(dict(data or {})),
        )

    def to_json(self) -> dict[str, Any]:
        """Encode the attempt.

        Returns:
            A JSON-ready dict with a ``version``.
        """
        return {
            "version": ATTEMPT_VERSION,
            "id": self.id,
            "kind": self.kind.value,
            "key": self.key,
            "ended": self.ended,
            "seconds": self.seconds,
            "position": self.position.to_json(),
            "picked": list(self.picked),
            "found": self.found,
            "missed": self.missed,
            "wrong": self.wrong,
            "data": dict(self.data),
        }

    @classmethod
    def from_json(cls, data: Any) -> Attempt:
        """Decode and validate an attempt written by ``to_json``.

        Args:
            data: Decoded JSON value.

        Returns:
            The attempt.

        Raises:
            ValueError: The value is malformed or has another version.
        """
        if not isinstance(data, dict) or data.get("version") != ATTEMPT_VERSION:
            raise ValueError("Not an attempt of this version")
        try:
            numbers = [data[k] for k in ("ended", "seconds")]
            counts = [data[k] for k in ("found", "missed", "wrong")]
            picked, extra = data["picked"], data["data"]
            attempt_id, key = data["id"], data["key"]
            kind, position = PuzzleKind(data["kind"]), data["position"]
        except KeyError as error:
            raise ValueError(f"An attempt is missing {error}") from None
        if not all(type(n) in (int, float) for n in numbers):
            raise ValueError("An attempt's times must be numbers")
        if not all(type(n) is int and n >= 0 for n in counts):
            raise ValueError("An attempt's counts must be whole numbers")
        if not isinstance(picked, list) or not all(type(c) is int for c in picked):
            raise ValueError("An attempt's picks must be cell numbers")
        if not isinstance(extra, dict):
            raise ValueError("An attempt's data must be an object")
        if not isinstance(attempt_id, str) or not isinstance(key, str):
            raise ValueError("An attempt's id and key must be text")
        return cls(
            id=attempt_id,
            kind=kind,
            key=key,
            ended=float(numbers[0]),
            seconds=float(numbers[1]),
            position=Position.from_json(position),
            picked=tuple(picked),
            found=counts[0],
            missed=counts[1],
            wrong=counts[2],
            data=MappingProxyType(extra),
        )


def practice_log_beside(history_directory: Path) -> PracticeLog:
    """Open the practice log that sits next to a history directory.

    Args:
        history_directory: The game history's directory.

    Returns:
        The log in the ``practice`` directory beside it.
    """
    return PracticeLog(history_directory.parent / "practice")


def _parse(text: str) -> Iterator[Attempt]:
    # A line that does not decode (a write cut short) is skipped.
    for line in text.splitlines():
        try:
            yield Attempt.from_json(json.loads(line))
        except ValueError:
            continue


def _encode(attempts: Iterable[Attempt]) -> bytes:
    return "".join(json.dumps(a.to_json()) + "\n" for a in attempts).encode("utf-8")


class PracticeLog:
    """The practice directory: an active file and compressed segments.

    ``roll_size`` is a parameter so tests can use a small number.
    """

    def __init__(self, directory: Path, roll_size: int = ROLL_SIZE) -> None:
        """Open a log; nothing is read or created yet.

        Args:
            directory: Where the files live.
            roll_size: Attempts in the active file before it is rolled.
        """
        self.directory = directory
        self.roll_size = roll_size
        self._count: int | None = None

    @property
    def current_path(self) -> Path:
        """Return the active file.

        Returns:
            Path of ``current.jsonl``.
        """
        return self.directory / CURRENT

    def segments(self) -> list[Path]:
        """List the closed segments.

        Returns:
            Paths, oldest first.
        """
        if not self.directory.is_dir():
            return []
        return sorted(p for p in self.directory.iterdir() if SEGMENT.fullmatch(p.name))

    def attempts(self) -> Iterator[Attempt]:
        """Read every attempt.

        Yields:
            Attempts, oldest first, each once.
        """
        seen: set[str] = set()
        for path in self.segments():
            for attempt in _read_segment(path):
                if attempt.id not in seen:
                    seen.add(attempt.id)
                    yield attempt
        for attempt in self._read_current():
            if attempt.id not in seen:
                seen.add(attempt.id)
                yield attempt

    def append(self, attempt: Attempt) -> None:
        """Add an attempt, rolling the active file when it is full.

        Args:
            attempt: The attempt to add.

        Raises:
            OSError: The attempt could not be written.
        """
        if self._count is None:
            self._count = sum(1 for _ in self._read_current())
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.current_path.open("ab") as handle:
            # A write that was cut short leaves no newline; start afresh.
            if handle.tell() and not self._ends_with_newline():
                handle.write(b"\n")
            handle.write((json.dumps(attempt.to_json()) + "\n").encode("utf-8"))
        self._count += 1
        if self._count >= self.roll_size:
            self.roll()

    def roll(self) -> None:
        """Compress the active file into the next segment.

        Raises:
            OSError: A file could not be written.
        """
        attempts = list(self._read_current())
        if attempts:
            segments = self.segments()
            number = int(segments[-1].name[:4]) + 1 if segments else 1
            path = self.directory / f"{number:04d}.jsonl.xz"
            write_atomic(path, lzma.compress(_encode(attempts)))
        self.current_path.unlink(missing_ok=True)
        self._count = 0

    def clear(self) -> None:
        """Delete the whole log.

        Raises:
            OSError: A file could not be deleted.
        """
        for path in [*self.segments(), self.current_path]:
            path.unlink(missing_ok=True)
        self._count = None

    def _ends_with_newline(self) -> bool:
        with self.current_path.open("rb") as handle:
            handle.seek(-1, 2)
            return handle.read(1) == b"\n"

    def _read_current(self) -> Iterator[Attempt]:
        try:
            text = self.current_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        yield from _parse(text)


def _read_segment(path: Path) -> Iterator[Attempt]:
    try:
        text = lzma.decompress(path.read_bytes()).decode("utf-8")
    except OSError, lzma.LZMAError, EOFError, ValueError:
        return
    yield from _parse(text)
