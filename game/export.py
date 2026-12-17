"""Export the game history as CSV, one row per record."""

from __future__ import annotations

import csv
from collections.abc import Iterable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from .history import GameRecord, HistoryStore, Summary

COLUMNS = (
    "id",
    "started",
    "ended",
    "mode",
    "name",
    "level",
    "outcome",
    "seconds",
    "assisted",
    "assists",
    "full",
    *Summary.__dataclass_fields__,
)


def _stamp(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).isoformat(timespec="seconds")


def row(record: GameRecord) -> list[object]:
    """Describe a record as one CSV row.

    Args:
        record: Any record, full or pruned.

    Returns:
        Values in ``COLUMNS`` order. Times are UTC; ``assists`` are
        joined with ``;``; an unknown metric is left empty.
    """
    summary = asdict(record.summary)
    return [
        record.id,
        _stamp(record.started),
        _stamp(record.ended),
        record.mode.kind.value,
        record.mode.name,
        record.level.value if record.level else "",
        record.outcome.value,
        record.seconds,
        int(record.assisted),
        ";".join(a.value for a in record.assists),
        int(record.full),
        *(
            "" if summary[name] is None else summary[name]
            for name in Summary.__dataclass_fields__
        ),
    ]


def write_csv(records: Iterable[GameRecord], path: Path) -> int:
    """Write the history to a CSV file.

    Args:
        records: Records to write, usually all of them.
        path: File to create or replace.

    Returns:
        The number of rows written.

    Raises:
        OSError: The file could not be written.
    """
    count = 0
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        for record in records:
            writer.writerow(row(record))
            count += 1
    return count


def export_history(history: HistoryStore, path: Path) -> str:
    """Write the whole history to a CSV file and say how it went.

    Args:
        history: The history to export.
        path: File to create or replace.

    Returns:
        A message for the player, also when the file cannot be written.
    """
    try:
        count = write_csv(history.records(), path)
    except OSError as error:
        return f"Could not export the history: {error}"
    return f"Exported {count} game{'' if count == 1 else 's'} to {path.name}."
