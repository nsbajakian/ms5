"""Crash log: uncaught errors written to ``crash.log`` next to the statistics.

A windowed build has no console, so an error in a Tk callback or at
start-up would otherwise be lost. Each entry holds the time, the
version, the platform and the traceback. The file is kept under
``MAX_BYTES``: when an entry would pass it, the oldest half is dropped.
"""

from __future__ import annotations

import platform
import sys
import traceback
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import Final

from .files import write_atomic
from .version import __version__

MAX_BYTES: Final = 256_000
SEPARATOR: Final = "=" * 72


def crash_log_path(stats_path: Path) -> Path:
    """Return where the crash log is kept for a statistics file.

    Args:
        stats_path: The statistics file (``MS5_STATS`` moves it).

    Returns:
        ``crash.log`` next to it.
    """
    return stats_path.parent / "crash.log"


def format_entry(
    kind: type[BaseException],
    error: BaseException,
    tb: TracebackType | None,
    now: datetime | None = None,
) -> str:
    """Render one crash entry.

    Args:
        kind: The exception's class.
        error: The exception.
        tb: Its traceback.
        now: When it happened; the current local time if omitted.

    Returns:
        The entry, ending in a newline.
    """
    stamp = (now or datetime.now().astimezone()).isoformat(timespec="seconds")
    lines = [
        SEPARATOR,
        f"{stamp}  ms5 {__version__}",
        f"Python {sys.version.split()[0]} on {platform.platform()}",
        "",
        *"".join(traceback.format_exception(kind, error, tb)).rstrip().splitlines(),
    ]
    return "\n".join(lines) + "\n"


def append_entry(path: Path, entry: str, limit: int = MAX_BYTES) -> None:
    """Add an entry to the log, dropping old entries to stay under a limit.

    When the log would pass the limit, whole entries are dropped from
    the start until at most half the limit is left (an entry longer than
    that is kept alone).

    Args:
        path: The crash log.
        entry: The entry from ``format_entry``.
        limit: Size limit in bytes.

    Raises:
        OSError: The log could not be written.
    """
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        text = ""
    text += entry
    if len(text.encode("utf-8")) > limit:
        entries = [e for e in text.split(SEPARATOR + "\n") if e]
        kept: list[str] = []
        size = 0
        for item in reversed(entries):
            size += len((SEPARATOR + "\n" + item).encode("utf-8"))
            if kept and size > limit // 2:
                break
            kept.append(item)
        text = "".join(SEPARATOR + "\n" + item for item in reversed(kept))
    write_atomic(path, text.encode("utf-8"))


def record_crash(
    path: Path,
    kind: type[BaseException],
    error: BaseException,
    tb: TracebackType | None,
) -> bool:
    """Write an uncaught error to the crash log, never raising.

    Args:
        path: The crash log.
        kind: The exception's class.
        error: The exception.
        tb: Its traceback.

    Returns:
        True when the entry was written.
    """
    try:
        append_entry(path, format_entry(kind, error, tb))
    except OSError:
        return False
    return True
