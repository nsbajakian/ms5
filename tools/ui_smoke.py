"""Scripted smoke test of the real Tk application.

Drives ui.App through Tk's event loop (root.after steps): generation on
the first click, chord, flags, probability overlay, hints, auto-play,
the proof window, save/load including error paths, and statistics. Prints each
check and exits non-zero if any fails.

Usage: python tools/ui_smoke.py   (needs a display; on Linux CI use xvfb-run)
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if TYPE_CHECKING:
    from ui import App

TIMEOUT_MS = 180_000


class Smoke:
    """Run steps one after another, waiting for background work between them."""

    def __init__(self, app: App, workdir: Path) -> None:
        self.app = app
        self.workdir = workdir
        self.failures = 0
        self.steps: list[Callable[[], None]] = []
        self.snapshot: tuple[dict[int, int], frozenset[int], str] | None = None
        self.before_tamper: dict[int, int] = {}
        self.started = 0.0

    def check(self, label: str, ok: bool, detail: object = "") -> None:
        print(f"[{'PASS' if ok else 'FAIL'}] {label}{f': {detail}' if detail else ''}")
        if not ok:
            self.failures += 1

    def panel(self) -> str:
        return self.app.explanation.get("1.0", "end").strip()

    def event(self, cell: int) -> tk.Event[tk.Canvas]:
        from ui.app import CELL

        x, y = self.app.game.grid.coords(cell)
        fake = SimpleNamespace(x=x * CELL + CELL // 2, y=y * CELL + CELL // 2)
        return cast("tk.Event[tk.Canvas]", fake)

    def run(self) -> None:
        self.app.root.after(TIMEOUT_MS, self.timeout)
        self.app.root.after(200, self.next)
        self.app.run()

    def next(self) -> None:
        if self.app.pending is not None or self.app.autoplay:
            self.app.root.after(30, self.next)
            return
        if not self.steps:
            self.app.root.after(100, self.app.root.destroy)
            return
        step = self.steps.pop(0)
        try:
            step()
        except Exception as error:
            self.check(f"step {step.__name__} raised", False, repr(error))
            self.steps.clear()
        self.app.root.after(30, self.next)

    def timeout(self) -> None:
        self.check("finished within the time limit", False, f"{TIMEOUT_MS} ms")
        self.steps.clear()
        self.app.autoplay = False
        self.app.root.destroy()


def build_steps(smoke: Smoke) -> None:
    from game import GameStatus
    from generator import Level
    from solver import ProbabilityStatus

    app = smoke.app
    save = smoke.workdir / "game.ms4.json"
    tampered = smoke.workdir / "tampered.ms4.json"

    def first_click(level: Level) -> Callable[[], None]:
        def click() -> None:
            app.new_game(level)
            grid = app.game.grid
            smoke.started = time.perf_counter()
            app.on_left(smoke.event(grid.cell(grid.width // 2, grid.height // 2)))
            smoke.check(
                f"{level.value}: generation runs in the background",
                app.pending is not None,
            )

        click.__name__ = f"first_click_{level.value}"
        return click

    def generated(level: Level) -> Callable[[], None]:
        def after() -> None:
            ms = (time.perf_counter() - smoke.started) * 1000
            smoke.check(
                f"{level.value}: first click opened a playing board",
                app.game.status is GameStatus.PLAYING and len(app.game.revealed) > 1,
                f"{len(app.game.revealed)} cells opened in {ms:.0f} ms",
            )

        after.__name__ = f"generated_{level.value}"
        return after

    def workers() -> None:
        smoke.check(
            "generator has workers", app.generator.workers >= 1, app.generator.workers
        )

    def save_before_start() -> None:
        ok = app.save_to(save)
        smoke.check(
            "save before the first click is refused",
            not ok and not save.exists() and "first click" in smoke.panel(),
            smoke.panel(),
        )
        app.show_proof()
        smoke.check(
            "proof before start is refused", "Start a game first" in smoke.panel()
        )

    def hint() -> None:
        app.show_hint()
        smoke.check(
            "hint highlights and explains a deduction",
            app.highlight is not None and len(smoke.panel()) > 20,
            smoke.panel()[:80],
        )

    def overlay() -> None:
        app._toggle(app.show_probability)
        odds = app.probabilities()
        smoke.check(
            "probability overlay shows exact probabilities",
            odds is not None and odds.status is ProbabilityStatus.EXACT,
            None if odds is None else f"{len(odds.mine_probability)} cells",
        )
        app._toggle(app.show_probability)
        smoke.check("probability overlay turns off", app.probabilities() is None)

    def flag() -> None:
        hidden = next(c for c in app.game.grid.cells() if c not in app.game.revealed)
        app.on_right(smoke.event(hidden))
        flagged = hidden in app.game.flags
        app.on_right(smoke.event(hidden))
        smoke.check(
            "right click flags and unflags", flagged and hidden not in app.game.flags
        )

    def chord() -> None:
        game, board = app.game, app.game.board
        assert board is not None
        for cell, clue in sorted(game.revealed.items()):
            neighbors = game.grid.neighbors(cell)
            hidden = [n for n in neighbors if n not in game.revealed]
            mines = [n for n in hidden if board.is_mine(n)]
            if clue and mines and len(hidden) > len(mines):
                for mine in mines:
                    app.on_right(smoke.event(mine))
                before = len(game.revealed)
                app.on_left(smoke.event(cell))
                smoke.check(
                    "left click on a satisfied number chords",
                    len(game.revealed) > before and game.status is GameStatus.PLAYING,
                    f"{len(game.revealed) - before} cells opened",
                )
                return
        smoke.check("found a number to chord", False)

    def save_game() -> None:
        ok = app.save_to(save)
        smoke.snapshot = (
            dict(app.game.revealed),
            app.game.flags,
            app.game.status.value,
        )
        smoke.check(
            "save writes a file", ok and save.exists(), f"{save.stat().st_size} bytes"
        )
        app.new_game(Level.BEGINNER)
        app.load_from(save)
        smoke.check("load runs in the background", app.pending is not None)

    def loaded() -> None:
        assert smoke.snapshot is not None
        revealed, flags, status = smoke.snapshot
        smoke.check(
            "loaded game matches the saved one",
            dict(app.game.revealed) == revealed
            and app.game.flags == flags
            and app.game.status.value == status,
            smoke.panel(),
        )
        data = json.loads(save.read_text(encoding="utf-8"))
        data["layout"] = data["layout"][1:]
        tampered.write_text(json.dumps(data), encoding="utf-8")
        smoke.before_tamper = dict(app.game.revealed)
        app.load_from(tampered)

    def tamper_rejected() -> None:
        smoke.check(
            "tampered save is rejected and the game is kept",
            "does not match" in smoke.panel()
            and dict(app.game.revealed) == smoke.before_tamper,
            smoke.panel(),
        )
        app.load_from(smoke.workdir / "missing.ms4.json")
        smoke.check("missing file is reported", "Could not open" in smoke.panel())

    def autoplay() -> None:
        app.toggle_autoplay()
        smoke.check("auto play starts", app.autoplay)

    def won() -> None:
        smoke.check("auto play wins the game", app.game.status is GameStatus.WON)
        windows = len(
            [w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel)]
        )
        app.show_proof()
        after = len(
            [w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel)]
        )
        smoke.check("proof window opens", after == windows + 1)
        app.root.update_idletasks()
        smoke.check(
            "no restart button after a win", not app.restart_button.winfo_ismapped()
        )

    def stats_after_assisted_win() -> None:
        entry = app.stats.stats.level(Level.BEGINNER)
        smoke.check(
            "assisted win is counted separately and sets no record",
            entry.assisted_won >= 1 and entry.won == 0 and entry.best_time is None,
            f"assisted {entry.assisted_won}/{entry.assisted_played}",
        )

    def manual_win() -> None:
        board = app.game.board
        assert board is not None
        for cell in board.grid.cells():
            if not board.is_mine(cell) and cell not in app.game.revealed:
                app.on_left(smoke.event(cell))
        smoke.check("opening every safe cell wins", app.game.status is GameStatus.WON)
        entry = app.stats.stats.level(Level.BEGINNER)
        smoke.check(
            "unassisted win sets a best time",
            entry.won == 1 and entry.best_time is not None,
            entry.best_time,
        )
        smoke.check(
            "status shows the new best time", "New best time!" in app.status.get()
        )
        stored = json.loads(app.stats.path.read_text(encoding="utf-8"))
        smoke.check(
            "statistics are saved to the given file",
            stored["levels"]["beginner"]["won"] == 1,
        )
        window = app.show_stats(confirm=lambda _question: True)
        texts = [w.cget("text") for w in window.winfo_children()[0].winfo_children()]
        smoke.check("statistics window lists the levels", "Beginner" in texts)
        reset = next(
            w
            for w in window.winfo_children()
            if isinstance(w, tk.Button) and w.cget("text") == "Reset…"
        )
        reset.invoke()
        smoke.check(
            "reset clears the statistics",
            app.stats.stats.level(Level.BEGINNER).won == 0,
        )
        window.destroy()

    def lose() -> None:
        board = app.game.board
        assert board is not None
        app.on_left(smoke.event(min(board.mines)))
        app.root.update_idletasks()
        smoke.check("clicking a mine loses", app.game.status is GameStatus.LOST)
        smoke.check(
            "restart button shown after a loss",
            bool(app.restart_button.winfo_ismapped()),
        )
        level = app.level
        app.restart_button.invoke()
        app.root.update_idletasks()
        smoke.check(
            "restart starts a new game at the same level",
            app.game.status is GameStatus.READY and app.level is level,
        )
        smoke.check(
            "restart button hidden again", not app.restart_button.winfo_ismapped()
        )
        smoke.check(
            "the loss is counted", app.stats.stats.level(Level.BEGINNER).lost == 1
        )

    def expert_size() -> None:
        grid = app.game.grid
        smoke.check("expert board is 30x16", (grid.width, grid.height) == (30, 16))
        app.show_hint()
        smoke.check("expert hint available", app.highlight is not None)

    smoke.steps = [
        workers,
        save_before_start,
        first_click(Level.BEGINNER),
        generated(Level.BEGINNER),
        hint,
        overlay,
        flag,
        chord,
        save_game,
        loaded,
        tamper_rejected,
        autoplay,
        won,
        stats_after_assisted_win,
        first_click(Level.BEGINNER),
        generated(Level.BEGINNER),
        manual_win,
        first_click(Level.BEGINNER),
        generated(Level.BEGINNER),
        lose,
        first_click(Level.EXPERT),
        generated(Level.EXPERT),
        expert_size,
    ]


def main() -> int:
    from ui import App

    with tempfile.TemporaryDirectory() as tmp:
        # Statistics go to a temporary file, never the user's real one.
        app = App(stats_path=Path(tmp) / "stats.json")
        smoke = Smoke(app, Path(tmp))
        build_steps(smoke)
        smoke.run()
        smoke.check("worker pool closed on exit", app.generator._pool is None)
    failed = f"{smoke.failures} check(s) failed."
    print(f"\n{'UI smoke test passed.' if smoke.failures == 0 else failed}")
    return 1 if smoke.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
