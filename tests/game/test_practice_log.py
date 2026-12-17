"""The practice log: attempts, their JSON form, and the files."""

from __future__ import annotations

import lzma
from pathlib import Path
from typing import Any

import pytest

from game.positions import Position
from game.practice_log import Attempt, PracticeLog, PuzzleKind
from tests.fixtures import ONE_TWO_ONE

POSITION = Position(ONE_TWO_ONE, frozenset({3, 4, 5, 6, 7, 8}))


def attempt(n: int = 0, **changes: Any) -> Attempt:
    values: dict[str, Any] = {
        "kind": PuzzleKind.FIND,
        "key": f"find:r:{n}",
        "ended": 1000.0 + n,
        "seconds": 2.5,
        "position": POSITION,
        "picked": [1],
        "found": 1,
        "missed": 0,
        "wrong": 0,
        "data": {"rule": "Subset"},
    }
    values.update(changes)
    return Attempt.new(**values)


def test_an_attempt_is_correct_when_nothing_is_missed_or_wrong() -> None:
    assert attempt().correct
    assert not attempt(missed=1).correct
    assert not attempt(wrong=1).correct
    assert dict(attempt(data=None).data) == {}
    assert attempt().id != attempt().id


def test_an_attempt_round_trips_through_json() -> None:
    original = attempt()
    data = original.to_json()
    assert data["version"] == 1
    assert data["kind"] == "find"
    assert data["picked"] == [1]
    assert Attempt.from_json(data) == original


def _json(**changes: Any) -> dict[str, Any]:
    data = attempt().to_json()
    data.update(changes)
    return data


def _without(key: str) -> dict[str, Any]:
    data = attempt().to_json()
    del data[key]
    return data


@pytest.mark.parametrize(
    "data",
    [
        [],
        _json(version=2),
        _without("key"),
        _json(kind="nope"),
        _json(ended="now"),
        _json(seconds=None),
        _json(found=-1),
        _json(wrong=1.0),
        _json(picked="1"),
        _json(picked=[1.5]),
        _json(data=[]),
        _json(id=3),
        _json(key=None),
        _json(position={}),
    ],
)
def test_malformed_attempts_are_rejected(data: Any) -> None:
    with pytest.raises(ValueError):
        Attempt.from_json(data)


def test_an_empty_log_has_nothing(tmp_path: Path) -> None:
    log = PracticeLog(tmp_path / "practice")
    assert log.segments() == []
    assert list(log.attempts()) == []


def test_attempts_are_appended_and_read_back(tmp_path: Path) -> None:
    log = PracticeLog(tmp_path / "practice")
    items = [attempt(n) for n in range(3)]
    for item in items:
        log.append(item)
    assert list(log.attempts()) == items
    # A fresh reader counts the active file before appending.
    again = PracticeLog(tmp_path / "practice", roll_size=4)
    again.append(attempt(3))
    assert again.segments() != []
    assert len(list(again.attempts())) == 4


def test_the_active_file_rolls_into_numbered_segments(tmp_path: Path) -> None:
    log = PracticeLog(tmp_path, roll_size=2)
    items = [attempt(n) for n in range(5)]
    for item in items:
        log.append(item)
    assert [p.name for p in log.segments()] == ["0001.jsonl.xz", "0002.jsonl.xz"]
    assert list(log.attempts()) == items


def test_rolling_an_empty_active_file_writes_no_segment(tmp_path: Path) -> None:
    log = PracticeLog(tmp_path)
    log.roll()
    assert log.segments() == []


def test_a_line_cut_short_is_skipped_and_the_next_starts_afresh(
    tmp_path: Path,
) -> None:
    log = PracticeLog(tmp_path)
    log.append(attempt(0))
    with log.current_path.open("ab") as handle:
        handle.write(b'{"version": 1, "id"')
    log.append(attempt(1))
    assert [a.key for a in log.attempts()] == ["find:r:0", "find:r:1"]


def test_an_attempt_in_two_files_is_read_once(tmp_path: Path) -> None:
    log = PracticeLog(tmp_path)
    item = attempt()
    log.append(item)
    text = log.current_path.read_bytes()
    for name in ("0001.jsonl.xz", "0002.jsonl.xz"):
        (tmp_path / name).write_bytes(lzma.compress(text))
    assert list(log.attempts()) == [item]


def test_an_unreadable_segment_is_skipped(tmp_path: Path) -> None:
    log = PracticeLog(tmp_path)
    (tmp_path / "0001.jsonl.xz").write_bytes(b"not xz")
    (tmp_path / "notes.txt").write_text("ignored")
    log.append(attempt())
    assert len(list(log.attempts())) == 1


def test_clearing_deletes_everything(tmp_path: Path) -> None:
    log = PracticeLog(tmp_path, roll_size=1)
    log.append(attempt(0))
    log.append(attempt(1))
    log.clear()
    assert list(log.attempts()) == []
    log.append(attempt(2))
    assert [a.key for a in log.attempts()] == ["find:r:2"]


def test_the_log_sits_beside_the_history(tmp_path: Path) -> None:
    from game.practice_log import practice_log_beside

    log = practice_log_beside(tmp_path / "history")
    assert log.directory == tmp_path / "practice"
