from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from game.crashlog import (
    SEPARATOR,
    append_entry,
    crash_log_path,
    format_entry,
    record_crash,
)
from game.version import __version__


def _raise() -> None:
    raise ValueError("boom")


def _entry(now: datetime | None = None) -> str:
    try:
        _raise()
    except ValueError as error:
        return format_entry(ValueError, error, error.__traceback__, now)
    raise AssertionError("unreachable")  # pragma: no cover


def test_path_is_next_to_the_statistics(tmp_path: Path) -> None:
    assert crash_log_path(tmp_path / "stats.json") == tmp_path / "crash.log"


def test_entry_names_time_version_and_traceback() -> None:
    entry = _entry(datetime(2026, 12, 21, 9, 30, tzinfo=UTC))
    lines = entry.splitlines()
    assert lines[0] == SEPARATOR
    assert lines[1] == f"2026-12-21T09:30:00+00:00  ms5 {__version__}"
    assert lines[2].startswith("Python ")
    assert "in _raise" in entry
    assert entry.endswith("ValueError: boom\n")


def test_entry_defaults_to_now() -> None:
    year = str(datetime.now().year)
    assert _entry().splitlines()[1].startswith(year)


def test_entries_accumulate(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "crash.log"
    append_entry(path, _entry())
    append_entry(path, _entry())
    assert path.read_text(encoding="utf-8").count(SEPARATOR) == 2


def test_old_entries_are_dropped_past_the_limit(tmp_path: Path) -> None:
    path = tmp_path / "crash.log"
    entries = [f"{SEPARATOR}\nentry {i}\n{'x' * 80}\n" for i in range(10)]
    size = len(entries[0].encode("utf-8"))
    for entry in entries:
        append_entry(path, entry, limit=size * 4)
    text = path.read_text(encoding="utf-8")
    assert len(text.encode("utf-8")) <= size * 4
    assert text.endswith(entries[-1])
    assert "entry 0\n" not in text
    assert text.startswith(SEPARATOR)


def test_an_entry_larger_than_the_limit_is_kept_alone(tmp_path: Path) -> None:
    path = tmp_path / "crash.log"
    append_entry(path, f"{SEPARATOR}\nsmall\n", limit=40)
    big = f"{SEPARATOR}\n{'y' * 100}\n"
    append_entry(path, big, limit=40)
    assert path.read_text(encoding="utf-8") == big


def test_record_crash_writes_and_reports(tmp_path: Path) -> None:
    path = tmp_path / "crash.log"
    error = ValueError("boom")
    assert record_crash(path, ValueError, error, None)
    assert "ValueError: boom" in path.read_text(encoding="utf-8")


def test_record_crash_never_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(path: Path, data: bytes) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("game.crashlog.write_atomic", fail)
    assert not record_crash(tmp_path / "crash.log", ValueError, ValueError(), None)
