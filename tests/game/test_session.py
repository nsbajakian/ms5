from __future__ import annotations

import itertools
import json
from collections.abc import Callable
from concurrent.futures import Executor, Future
from pathlib import Path
from typing import Any, ParamSpec, TypeVar

import pytest

from game import (
    Game,
    GameStatus,
    Session,
    StatsRecorder,
    dumps,
    status_line,
)
from game.session import GENERATING, LOADING
from generator import Generator, Level

P = ParamSpec("P")
T = TypeVar("T")


class StepExecutor(Executor):
    """Hold submitted work until ``run`` is called, like a busy thread."""

    def __init__(self) -> None:
        self.queue: list[tuple[Future[Any], Callable[[], Any]]] = []
        self.shut_down = False

    def submit(
        self, fn: Callable[P, T], /, *args: P.args, **kwargs: P.kwargs
    ) -> Future[T]:
        future: Future[T] = Future()
        self.queue.append((future, lambda: fn(*args, **kwargs)))
        return future

    def run(self) -> None:
        queue, self.queue = self.queue, []
        for future, work in queue:
            try:
                future.set_result(work())
            except Exception as error:
                future.set_exception(error)

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        self.shut_down = True


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class Harness:
    def __init__(self, tmp_path: Path, level: Level = Level.BEGINNER) -> None:
        self.executor = StepExecutor()
        self.clock = Clock()
        self.said: list[str] = []
        self.generator = Generator()
        self.session = Session(
            self.generator,
            StatsRecorder(tmp_path / "stats.json"),
            say=self.said.append,
            executor=self.executor,
            clock=self.clock,
            seeds=itertools.count(1).__next__,
            level=level,
        )

    def first_click(self) -> None:
        grid = self.session.game.grid
        assert self.session.open_cell(grid.cell(grid.width // 2, grid.height // 2))
        assert self.session.busy
        self.executor.run()
        assert self.session.poll()

    def win(self) -> None:
        self.first_click()
        game = self.session.game
        while game.status is GameStatus.PLAYING:
            self.clock.now += 1.0
            game.auto_step(self.clock.now)


def test_a_session_starts_a_game_at_its_level(tmp_path: Path) -> None:
    h = Harness(tmp_path, Level.ADVANCED)
    session = h.session
    assert session.level is Level.ADVANCED
    assert session.seed == 1
    assert session.game.status is GameStatus.READY
    assert not session.busy
    assert not session.poll()  # nothing pending
    assert session.status_text() == status_line(session.game, h.clock.now)


def test_new_games_keep_or_change_the_level(tmp_path: Path) -> None:
    session = Harness(tmp_path).session
    first = session.game
    assert session.new_game()
    assert session.game is not first
    assert session.level is Level.BEGINNER
    assert session.seed == 2
    assert session.new_game(Level.EXPERT)
    assert session.level is Level.EXPERT
    assert session.game.grid.width == 30


def test_the_first_click_generates_in_the_background(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    game = session.game
    assert session.open_cell(0)
    assert session.busy
    assert session.status_text() == GENERATING
    assert not session.poll()  # still running
    # While busy, every action is ignored.
    assert not session.open_cell(1)
    assert not session.flag_cell(1)
    assert not session.new_game()
    assert not session.save(tmp_path / "x.ms5.json")
    assert not session.load(tmp_path / "x.ms5.json")
    assert session.game is game
    h.executor.run()
    assert session.poll()
    assert not session.busy
    assert game.status is GameStatus.PLAYING
    assert 0 in game.revealed


def test_generation_errors_surface_when_polled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = Harness(tmp_path)

    def fail(_cell: int, _now: float) -> frozenset[int]:
        raise RuntimeError("no board")

    monkeypatch.setattr(h.session.game, "reveal", fail)
    h.session.open_cell(0)
    h.executor.run()
    with pytest.raises(RuntimeError, match="no board"):
        h.session.poll()
    assert not h.session.busy


def test_moves_after_the_first_click(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    session = h.session
    game = session.game
    board = game.board
    assert board is not None
    hidden = [c for c in game.grid.cells() if c not in game.revealed]
    safe = next(c for c in hidden if not board.is_mine(c))
    assert session.flag_cell(safe)
    assert safe in game.flags
    assert session.flag_cell(safe)
    assert session.open_cell(safe)
    assert safe in game.revealed
    # Opening an opened number chords it.
    opened = len(game.revealed)
    assert session.open_cell(safe)
    assert len(game.revealed) >= opened
    assert not session.busy


def test_a_win_records_a_best_time_notice(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.win()
    session = h.session
    assert session.game.status is GameStatus.WON
    session.update()
    assert session.notice.startswith("  New best time! ")
    assert session.status_text().endswith(session.notice)
    session.update()  # recorded once; the notice stays
    assert session.notice
    assert session.new_game()
    assert session.notice == ""


def test_a_loss_records_no_notice(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    game = h.session.game
    board = game.board
    assert board is not None
    mine = next(c for c in game.grid.cells() if board.is_mine(c))
    h.session.open_cell(mine)
    h.session.update()
    assert game.status is GameStatus.LOST
    assert h.session.notice == ""
    assert h.session.stats.stats.level(Level.BEGINNER).lost == 1


def test_saving(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    assert not session.save(None)
    assert h.said == ["Nothing to save before the first click"]
    h.first_click()
    assert not session.save(None)  # only checks; nothing written
    assert not session.save(tmp_path)  # a folder cannot be written
    assert h.said[-1].startswith("Could not save: ")
    target = tmp_path / "game.ms5.json"
    assert session.save(target)
    assert h.said[-1] == "Saved to game.ms5.json."
    assert json.loads(target.read_text(encoding="utf-8"))["version"]


def test_loading_a_save(tmp_path: Path) -> None:
    source = Harness(tmp_path / "a", Level.INTERMEDIATE)
    source.first_click()
    source.clock.now += 7.0
    path = tmp_path / "game.ms5.json"
    path.write_text(dumps(source.session.game, source.clock.now), encoding="utf-8")

    h = Harness(tmp_path)
    session = h.session
    assert session.level is Level.BEGINNER
    assert session.load(path)
    assert session.busy
    assert session.status_text() == LOADING
    h.clock.now += 30.0  # loading time does not count as play
    h.executor.run()
    assert session.poll()
    loaded = session.game
    assert loaded.generated is not None
    assert loaded.revealed == source.session.game.revealed
    assert loaded.elapsed(h.clock.now) == pytest.approx(7.0)
    assert session.level is Level.INTERMEDIATE
    assert session.stats.assisted
    assert h.said[-1] == "Game loaded."


def test_loading_problems_are_reported(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    assert not session.load(tmp_path / "missing.ms5.json")
    assert h.said[-1].startswith("Could not open: ")
    bad = tmp_path / "bad.ms5.json"
    bad.write_text("{}", encoding="utf-8")
    game = session.game
    assert session.load(bad)
    h.executor.run()
    assert session.poll()
    assert session.game is game
    assert h.said[-1].startswith("Malformed save")


def test_close_stops_work_and_the_generator(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.session.close()
    assert h.executor.shut_down


def test_a_default_session_uses_a_thread(tmp_path: Path) -> None:
    session = Session(Generator(), StatsRecorder(tmp_path / "stats.json"))
    assert session.open_cell(0)
    session._pending.result(timeout=60)  # type: ignore[union-attr]
    assert session.poll()
    assert session.game.status is GameStatus.PLAYING
    session.close()


def test_status_line() -> None:
    game = Game.for_level(Level.BEGINNER)
    assert status_line(game, 0.0) == "Mines  10   Time    0   Click anywhere to start"
