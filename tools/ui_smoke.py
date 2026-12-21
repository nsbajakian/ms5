"""Scripted smoke test of the real Tk application.

Drives ui.App through Tk's event loop (root.after steps): generation on
the first click, chord, flags, probability overlay, hints, auto-play,
the proof window, save/load including error paths, statistics, undoing a
loss, the replay analysis window, probability training and its
calibration chart, safe marks (by key and by the
right-click cycle), effective numbers, the flag check, pause and the
autosave with its offer to resume. Prints each
check and exits non-zero if any fails.

Usage: python tools/ui_smoke.py   (needs a display; on Linux CI use xvfb-run)
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import time
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import ttk
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if TYPE_CHECKING:
    from ui import App
    from ui.editor_window import EditorWindow
    from ui.lesson_window import LessonWindow
    from ui.probability_window import ProbabilityWindow
    from ui.puzzle_window import PuzzleWindow
    from ui.replay_window import ReplayWindow

TIMEOUT_MS = 180_000
LEFT, RIGHT = "left", "right"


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
        self.saved_elapsed = 0.0
        self.replay: ReplayWindow | None = None
        self.wrong_flag = -1
        self.rung = 0
        self.puzzle: PuzzleWindow | None = None
        self.estimates: ProbabilityWindow | None = None
        self.lessons: LessonWindow | None = None
        self.autosaved = ""
        self.questions: list[str] = []
        self.editor: EditorWindow | None = None
        self.waits = 0

    def check(self, label: str, ok: bool, detail: object = "") -> None:
        print(f"[{'PASS' if ok else 'FAIL'}] {label}{f': {detail}' if detail else ''}")
        if not ok:
            self.failures += 1

    def item(self, item: int | str, option: str) -> str:
        # One option of a canvas item (the stubs leave ``itemcget`` untyped).
        return str(self.app.canvas.itemcget(item, option))  # type: ignore[no-untyped-call]

    def panel(self) -> str:
        return self.app.explanation.get("1.0", "end").strip()

    def event(self, cell: int) -> tk.Event[tk.Canvas]:
        # Cells scale with the screen's DPI and zoom, so use the live size.
        x, y = self.app.board_view.center(cell, self.app.game.grid)
        fake = SimpleNamespace(x=round(x), y=round(y))
        return cast("tk.Event[tk.Canvas]", fake)

    def click(self, cell: int, button: str = LEFT) -> None:
        # A whole click, as the mouse settings see it: press, then release.
        from game import MouseButton

        which = MouseButton.RIGHT if button == RIGHT else MouseButton.LEFT
        self.app.press(which, self.event(cell))
        self.app.release(which, self.event(cell))

    def key(self, keysym: str, state: int = 0) -> None:
        # A key press, as the app's key binding sees it.
        self.app.on_key(SimpleNamespace(keysym=keysym, state=state))

    def run(self) -> None:
        self.app.root.after(TIMEOUT_MS, self.timeout)
        self.app.root.after(200, self.next)
        self.app.run()

    def next(self) -> None:
        if self.app.session.busy or self.app.autoplay:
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


def _walk(widget: tk.Misc) -> list[tk.Misc]:
    """List a widget's descendants, depth first."""
    found: list[tk.Misc] = []
    for child in widget.winfo_children():
        found.append(child)
        found.extend(_walk(child))
    return found


def same_width_as_board(smoke: Smoke, label: str) -> None:
    """Check that the panel and window are no wider than the board."""
    app = smoke.app
    app.root.update_idletasks()
    board = app.canvas.winfo_reqwidth()
    sizes = (board, app.explanation.winfo_reqwidth(), app.root.winfo_reqwidth())
    # The window adds 8 pixels of padding on each side of the board.
    smoke.check(
        f"{label}: panel and window follow the board width",
        app.explanation.winfo_reqwidth() <= board
        and app.root.winfo_reqwidth() == board + 16,
        f"board, panel, window = {sizes}",
    )


def build_steps(smoke: Smoke) -> None:
    from game import GameStatus, MouseButton
    from generator import Level
    from solver import ProbabilityStatus

    app = smoke.app
    save = smoke.workdir / "game.ms5.json"
    tampered = smoke.workdir / "tampered.ms5.json"

    def first_click(level: Level) -> Callable[[], None]:
        def click() -> None:
            app.new_game(level)
            grid = app.game.grid
            smoke.started = time.perf_counter()
            smoke.click(grid.cell(grid.width // 2, grid.height // 2))
            smoke.check(
                f"{level.value}: generation runs in the background",
                app.session.busy,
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
            "generator has workers",
            app.session.generator.workers >= 1,
            app.session.generator.workers,
        )
        smoke.check(
            "worker pool starts in the background",
            app.session.generator._warmup is not None,
            f"ready: {app.session.generator.ready}",
        )

    def menus() -> None:
        # The app uses the dark bar only on Windows; check both kinds here
        # so every platform exercises both.
        from ui.app import ASSIST_MENU, REPLAY_LABEL
        from ui.menus import (
            SEPARATOR,
            DarkMenuBar,
            Menu,
            MenuEntry,
            NativeMenuBar,
            use_dark_menu,
        )

        smoke.check(
            "app uses the menu bar for this platform",
            isinstance(app.menu_bar, DarkMenuBar if use_dark_menu() else NativeMenuBar)
            and not app.menu_bar.is_enabled(ASSIST_MENU, REPLAY_LABEL),
        )
        window = tk.Toplevel(app.root)
        chosen: list[str] = []
        check = tk.BooleanVar(window, value=False)
        entries = [
            MenuEntry("Check", lambda: chosen.append("check"), "C", variable=check),
            SEPARATOR,
            MenuEntry("Go", lambda: chosen.append("go")),
            MenuEntry("Later", lambda: chosen.append("later"), enabled=False),
        ]
        bar = DarkMenuBar(window, app.theme, [Menu("Test", entries)])
        popup = bar.show("Test")
        window.update_idletasks()
        rows = [w for w in popup.winfo_children()[0].winfo_children()]
        buttons = [w for w in rows if isinstance(w, ttk.Button)]
        smoke.check(
            "dark menu lists entries and a separator",
            len(rows) == 4 and len(buttons) == 3,
            [w.winfo_class() for w in rows],
        )
        smoke.check(
            "dark menu shows a disabled entry",
            buttons[2].instate(["disabled"]),
        )
        buttons[0].invoke()
        smoke.check(
            "dark menu check item toggles and runs",
            check.get() and chosen == ["check"] and bar.popup is None,
        )
        smoke.check(
            "dark menu marks a checked item",
            str(
                bar.show("Test").winfo_children()[0].winfo_children()[0].cget("text")
            ).startswith("✓"),
        )
        bar.toggle("Test")
        smoke.check("dark menu toggles closed", bar.popup is None)
        bar.set_enabled("Test", "Later", True)
        bar.show("Test")
        later = bar.popup.winfo_children()[0].winfo_children()[3] if bar.popup else None
        smoke.check(
            "dark menu entry can be enabled",
            isinstance(later, ttk.Button) and not later.instate(["disabled"]),
        )
        bar.close()
        window.destroy()

    def scaling() -> None:
        from ui.scaling import cell_size, fit_cell

        root = app.root
        grid = app.game.grid
        screen = (root.winfo_screenwidth(), root.winfo_screenheight())
        original = float(root.tk.call("tk", "scaling"))
        try:
            # 144 DPI (150%): tk scaling is pixels per point.
            root.tk.call("tk", "scaling", 144 / 72)
            app.refresh_scaling()
            expected = fit_cell(
                cell_size(1.5, app.zoom_index), grid.width, grid.height, screen
            )
            smoke.check(
                "cell size follows a forced 150% scaling",
                abs(app.dpi - 1.5) < 0.01 and app.board_view.cell_size == expected,
                f"dpi {app.dpi:.2f}, cell {app.board_view.cell_size}px",
            )
            before = app.board_view.cell_size
            app.zoom_in()
            bigger = app.board_view.cell_size
            app.reset_zoom()
            smoke.check(
                "zoom in grows cells and reset restores them",
                bigger >= before and app.board_view.cell_size == before,
                f"{before} -> {bigger} -> {app.board_view.cell_size}px",
            )
        finally:
            root.tk.call("tk", "scaling", original)
            app.refresh_scaling()

    def keyboard_start() -> None:
        app.new_game(Level.BEGINNER)
        app.move_cursor(1, 0)  # first press shows the cursor
        shown = app.cursor
        app.move_cursor(1, 0)
        smoke.check(
            "arrow key shows, then moves, the keyboard cursor",
            shown is not None and app.cursor is not None and app.cursor != shown,
        )
        smoke.started = time.perf_counter()
        app.activate_cursor()
        smoke.check("Space/Enter opens the cursor cell", app.session.busy)

    def keyboard_flag() -> None:
        grid = app.game.grid
        opened = app.cursor in app.game.revealed
        smoke.check("keyboard open started the game", opened, app.game.status.value)
        hidden = next(c for c in grid.cells() if c not in app.game.revealed)
        # Walk the cursor to a hidden cell with arrow moves, then flag it.
        while app.cursor != hidden:
            assert app.cursor is not None
            x, y = grid.coords(app.cursor)
            tx, ty = grid.coords(hidden)
            app.move_cursor((tx > x) - (tx < x), (ty > y) - (ty < y))
        app.flag_cursor()
        smoke.check("F flags the cursor cell", hidden in app.game.flags)
        app.flag_cursor()
        app.on_motion(smoke.event(hidden))
        smoke.check("mouse movement hides the cursor", app.cursor is None)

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

    def switch(variable: tk.BooleanVar, name: str) -> None:
        # Flip an Assist menu check as its menu entry does.
        variable.set(not variable.get())
        app._assist_switched(variable, name)

    def assist_question() -> None:
        asked: list[str] = []
        answers = [False, False, True]

        def answer(question: str) -> bool:
            asked.append(question)
            return answers.pop(0)

        app.ask_assist = answer
        app.show_hint()
        smoke.check(
            "declining the assist question gives no hint",
            len(asked) == 1
            and asked[0].startswith("A hint marks this game as assisted")
            and app.highlight is None
            and not app.session.stats.assisted,
            asked,
        )
        app.toggle_probability()
        smoke.check(
            "declining turns the overlay back off",
            len(asked) == 2
            and not app.show_probability.get()
            and not app.session.stats.assisted,
        )
        app.show_hint()
        smoke.check(
            "accepting the assist question gives the hint",
            len(asked) == 3
            and app.highlight is not None
            and app.session.stats.assisted,
        )
        app.toggle_probability()
        app.toggle_probability()
        smoke.check("an assisted game is not asked about again", len(asked) == 3)
        app.ask_assist = lambda question: True

    def hint() -> None:
        app.show_hint()
        smoke.check(
            "hint highlights and explains a deduction",
            app.highlight is not None and len(smoke.panel()) > 20,
            smoke.panel()[:80],
        )

    def why_not_main() -> None:
        from game import AssistKind
        from game.whynot import Verdict, why_not
        from ui.app import ASSIST_MENU, WHY_NOT_LABEL

        smoke.check(
            "the Assist menu offers Why not?",
            app.menu_bar.is_enabled(ASSIST_MENU, WHY_NOT_LABEL),
        )
        state = app.game.knowledge()
        undecided = [
            c
            for c in sorted(state.unknown)
            if why_not(state, c).verdict is Verdict.UNDECIDED
        ]
        app.ask_why_not()
        smoke.check("Why not? waits for a cell", app.session.asking)
        # Any hidden cell will do for the ask itself.
        cell = (undecided or sorted(state.unknown))[0]
        opened = len(app.game.revealed)
        app.open_cell(cell)
        smoke.check(
            "the next click asks instead of opening",
            len(app.game.revealed) == opened and not app.session.asking,
        )
        smoke.check(
            "asking during play marks the game assisted",
            AssistKind.WHY_NOT in app.session.stats.assists,
        )
        if undecided:
            app.session.ask_why_not()
            window = app.answer_why_not(cell)
            smoke.check(
                "an undecided cell shows two layouts",
                window is not None and len(window.views) == 2,
            )
            if window is not None:
                window.window.destroy()
        decided = [
            c
            for c in sorted(state.unknown)
            if why_not(state, c).verdict is Verdict.SAFE
        ]
        if decided:
            app.session.ask_why_not()
            smoke.check(
                "a decided cell is explained on the board",
                app.answer_why_not(decided[0]) is None and app.highlight is not None,
            )

    def confirm_risky() -> None:
        from ui.app import ASSIST_MENU, CONFIRM_LABEL

        generated = app.game.generated
        assert generated is not None
        mine = min(generated.board.mines - app.game.flags)
        asked: list[str] = []
        answers = [False, True]

        def answer(question: str) -> bool:
            asked.append(question)
            return answers.pop(0)

        app.ask_risky = answer
        smoke.check(
            "risky-click toggle is in the Assist menu",
            app.menu_bar.is_enabled(ASSIST_MENU, CONFIRM_LABEL),
        )
        switch(app.confirm_risky, "Confirm risky clicks")
        app.open_cell(mine)
        smoke.check(
            "declining a risky click leaves the cell closed",
            len(asked) == 1 and mine not in app.game.revealed,
        )
        # The keyboard path asks the same question; "yes" plays the move.
        app.keyboard.cell = mine
        app.activate_cursor()
        smoke.check(
            "confirming a risky click from the keyboard plays it",
            len(asked) == 2 and app.game.status is not GameStatus.PLAYING,
        )
        app.undo()
        smoke.check(
            "the risky move can be undone", app.game.status is GameStatus.PLAYING
        )
        switch(app.confirm_risky, "Confirm risky clicks")

    def overlay() -> None:
        app.toggle_probability()
        odds = app.session.probabilities()
        smoke.check(
            "probability overlay shows exact probabilities",
            odds is not None and odds.status is ProbabilityStatus.EXACT,
            None if odds is None else f"{len(odds.mine_probability)} cells",
        )
        app.toggle_probability()
        smoke.check(
            "probability overlay turns off", app.session.probabilities() is None
        )

    def flag() -> None:
        hidden = next(c for c in app.game.grid.cells() if c not in app.game.revealed)
        smoke.click(hidden, RIGHT)
        flagged = hidden in app.game.flags
        smoke.click(hidden, RIGHT)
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
                    smoke.click(mine, RIGHT)
                before = len(game.revealed)
                rebuilds = app.board_view.full_redraws
                smoke.click(cell)
                smoke.check(
                    "left click on a satisfied number chords",
                    len(game.revealed) > before and game.status is GameStatus.PLAYING,
                    f"{len(game.revealed) - before} cells opened",
                )
                cells = game.grid.size
                smoke.check(
                    "a move updates cells without a full redraw",
                    app.board_view.full_redraws == rebuilds
                    and len(app.canvas.find_all()) == 2 * cells,
                    f"{len(app.canvas.find_all())} canvas items for {cells} cells",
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
        smoke.saved_elapsed = float(json.loads(save.read_text("utf-8"))["elapsed"])
        app.new_game(Level.BEGINNER)
        # Make this load take a second, so the check below shows that the
        # time spent loading is not added to the game clock.
        import game.session

        namespace = vars(game.session)
        real_loads = namespace["loads"]

        def slow_loads(*args: object, **kwargs: object) -> object:
            time.sleep(1.0)
            namespace["loads"] = real_loads
            return real_loads(*args, **kwargs)

        namespace["loads"] = slow_loads
        app.load_from(save)
        smoke.check("load runs in the background", app.session.busy)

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
        drift = app.game.elapsed(time.monotonic()) - smoke.saved_elapsed
        smoke.check(
            "a 1 s load does not count as play time",
            -0.05 <= drift < 0.3,
            f"clock {drift:+.2f} s vs the save",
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
        app.load_from(smoke.workdir / "missing.ms5.json")
        smoke.check("missing file is reported", "Could not open" in smoke.panel())

    def autoplay() -> None:
        smoke.key("A", 0x2)  # Caps Lock on, no Shift
        smoke.check("Caps Lock A does not start auto play", not app.autoplay)
        smoke.key("A", 0x1)  # Shift+A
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
        entry = app.session.stats.stats.level(Level.BEGINNER)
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
                smoke.click(cell)
        smoke.check("opening every safe cell wins", app.game.status is GameStatus.WON)
        entry = app.session.stats.stats.level(Level.BEGINNER)
        smoke.check(
            "unassisted win sets a best time",
            entry.won == 1 and entry.best_time is not None,
            entry.best_time,
        )
        smoke.check(
            "status shows the new best time", "New best time!" in app.status.get()
        )
        stored = json.loads(app.session.stats.path.read_text(encoding="utf-8"))
        smoke.check(
            "statistics are saved to the given file",
            stored["levels"]["beginner"]["won"] == 1,
        )
        window = app.show_stats(confirm=lambda _question: True)
        texts = [w.cget("text") for w in _walk(window) if isinstance(w, tk.Label)]
        smoke.check("statistics window lists the levels", "Beginner" in texts)
        best = app.session.stats.bests.get("level:beginner")
        smoke.check(
            "the win sets a personal best with split times",
            best is not None and None not in best.splits,
            None if best is None else best.splits,
        )
        smoke.check(
            "statistics window shows the best splits",
            any(" / " in str(t) and str(t).endswith(" s") for t in texts),
            texts,
        )
        smoke.check(
            "the win notice gives the split times",
            "25% " in app.status.get() and "75% " in app.status.get(),
            app.status.get(),
        )
        records = list(app.session.stats.history.records())
        smoke.check(
            "the win is the newest record in the history",
            records[-1].outcome.value == "won" and records[-1].full,
            len(records),
        )
        export = app.session.stats.path.parent / "export.csv"
        app.export_history(export)
        smoke.check(
            "history exports as CSV",
            len(export.read_text().splitlines()) == len(records) + 1,
        )
        add = next(
            w
            for w in _walk(window)
            if isinstance(w, ttk.Button) and w.cget("text") == "Add goal"
        )
        # A combo box is a ttk.Entry too; the goal's target is a plain one.
        entry_box = next(w for w in _walk(window) if type(w) is ttk.Entry)
        entry_box.insert(0, "1")
        add.invoke()
        smoke.check(
            "adding a goal saves it",
            [g.text for g in app.goals.goals] == ["Win 1 in a row at Beginner"],
        )
        texts = [w.cget("text") for w in _walk(window) if isinstance(w, tk.Label)]
        smoke.check("the goal shows its progress", any("done" in t for t in texts))
        remove = next(
            w
            for w in _walk(window)
            if isinstance(w, ttk.Button) and w.cget("text") == "Remove"
        )
        remove.invoke()
        smoke.check("removing a goal forgets it", app.goals.goals == [])
        window.destroy()

    def ghost() -> None:
        from ui.app import GHOST_LABEL

        session = app.session
        smoke.check(
            "the ghost strip is off by default",
            not app.show_ghost.get() and not app.ghost_strip.shown,
        )
        app._show_status()
        smoke.check("no ghost strip while the option is off", not app.ghost_strip.shown)
        app.show_ghost.set(True)
        app._show_status()
        smoke.check(
            "the ghost strip shows against the best run",
            app.ghost_strip.shown and session.ghost() is not None,
        )
        app.root.update_idletasks()
        smoke.check(
            "the ghost strip is mapped and has text",
            app.ghost_strip.canvas.winfo_ismapped()
            and app.ghost_strip.ghost is not None
            and "Ghost" in app.ghost_strip.ghost.text,
        )
        smoke.check("watching the ghost is no assist", not session.stats.assisted)
        smoke.check(
            "View menu has the ghost entry",
            app.menu_bar.is_enabled("View", GHOST_LABEL),
        )
        session.stats.start(app.game, None)  # a custom board has no best
        app._show_status()
        smoke.check("no ghost strip on a custom board", not app.ghost_strip.shown)
        session.stats.start(app.game, Level.BEGINNER)
        app.show_ghost.set(False)
        app._show_status()
        smoke.check(
            "the strip hides when the option is turned off", not app.ghost_strip.shown
        )

    def reset_stats() -> None:
        window = app.show_stats(confirm=lambda _question: True)
        reset = next(
            w
            for w in _walk(window)
            if isinstance(w, ttk.Button) and w.cget("text") == "Reset…"
        )
        reset.invoke()
        smoke.check(
            "reset clears the statistics",
            app.session.stats.stats.level(Level.BEGINNER).won == 0,
        )
        smoke.check(
            "reset clears the personal bests",
            app.session.stats.bests.get("level:beginner") is None,
        )
        window.destroy()

    def lose() -> None:
        from ui.app import ASSIST_MENU, GAME_MENU, REPLAY_LABEL, UNDO_LABEL

        board = app.game.board
        assert board is not None
        menu = app.menu_bar
        smoke.check(
            "replay is refused while the game is in progress",
            app.show_replay() is None
            and "give away" in smoke.panel()
            and not menu.is_enabled(ASSIST_MENU, REPLAY_LABEL),
            smoke.panel(),
        )
        # A flag on a safe cell is a wrong assumption the replay must find.
        safe_hidden = next(
            c
            for c in board.grid.cells()
            if not board.is_mine(c) and c not in app.game.revealed
        )
        smoke.click(safe_hidden, RIGHT)
        smoke.wrong_flag = safe_hidden
        # Click a mine at its edge toward a cell the view proves safe: the
        # app asks whether that was a misclick before recording the loss.
        from game.practice import proven_safe

        game = app.game
        grid = game.grid
        safe = proven_safe(game) - game.revealed.keys()
        edge = next(
            (
                (mine, cell)
                for cell in sorted(safe)
                for mine in grid.neighbors(cell)
                if board.is_mine(mine)
            ),
            None,
        )
        asked: list[str] = []

        def answer(question: str) -> bool:
            asked.append(question)
            return False

        app.ask_misclick = answer
        if edge is None:
            smoke.click(min(board.mines))
        else:
            mine, cell = edge
            size = app.board_view.cell_size
            (mx, my), (cx, cy) = grid.coords(mine), grid.coords(cell)
            point = SimpleNamespace(
                x=int((mx + 0.5 + 0.45 * (cx - mx)) * size),
                y=int((my + 0.5 + 0.45 * (cy - my)) * size),
            )
            event = cast("tk.Event[tk.Canvas]", point)
            app.press(MouseButton.LEFT, event)
            app.release(MouseButton.LEFT, event)
            last = app.session.stats.last_record
            smoke.check(
                "a click at a mine's edge by a safe cell asks about a misclick",
                len(asked) == 1
                and "edge of" in asked[0]
                and last is not None
                and not last.misclick,
                asked,
            )
        app.ask_misclick = lambda question: False
        app.root.update_idletasks()
        smoke.check("clicking a mine loses", app.game.status is GameStatus.LOST)
        smoke.check(
            "replay menu entry is enabled after the game",
            menu.is_enabled(ASSIST_MENU, REPLAY_LABEL),
        )
        smoke.check(
            "undo offered after a loss",
            bool(app.undo_button.winfo_ismapped())
            and menu.is_enabled(GAME_MENU, UNDO_LABEL),
        )
        # The buttons must not squeeze the status text out of its two lines.
        label = app.status_bar.label
        probe = tk.Label(
            app.root,
            text=app.status.get(),
            font=label.cget("font"),
            wraplength=label.cget("wraplength"),
            justify="left",
        )
        smoke.check(
            "status text still fits with Undo offered",
            probe.winfo_reqheight() <= label.winfo_reqheight(),
            (probe.winfo_reqheight(), label.winfo_reqheight()),
        )
        probe.destroy()
        bar = app.status_bar.frame
        smoke.check(
            "both buttons are fully inside the bar",
            all(
                b.winfo_rooty() >= bar.winfo_rooty()
                and b.winfo_rooty() + b.winfo_height()
                <= bar.winfo_rooty() + bar.winfo_height()
                for b in (app.undo_button, app.restart_button)
            ),
            (bar.winfo_height(), app.undo_button.winfo_height()),
        )
        same_width_as_board(smoke, "beginner with Undo offered")
        revealed_at_loss = dict(app.game.revealed)
        app.undo_button.invoke()
        app.root.update_idletasks()
        smoke.check(
            "undo returns to just before the losing click",
            app.game.status is GameStatus.PLAYING
            and dict(app.game.revealed) == revealed_at_loss
            and "practice" in smoke.panel()
            and app.session.stats.assisted,
            smoke.panel(),
        )
        smoke.check(
            "undo, Restart and replay are withdrawn while playing",
            not app.undo_button.winfo_ismapped()
            and not app.restart_button.winfo_ismapped()
            and not menu.is_enabled(GAME_MENU, UNDO_LABEL)
            and not menu.is_enabled(ASSIST_MENU, REPLAY_LABEL),
        )
        smoke.click(min(board.mines))
        app.root.update_idletasks()
        smoke.check("the game can be lost again", app.game.status is GameStatus.LOST)
        smoke.replay = app.show_replay()
        smoke.check("replay window opens after a loss", smoke.replay is not None)
        smoke.check(
            "restart button shown after a loss",
            bool(app.restart_button.winfo_ismapped()),
        )
        same_width_as_board(smoke, "beginner after a loss")
        level = app.session.level
        app.restart_button.invoke()
        app.root.update_idletasks()
        smoke.check(
            "restart starts a new game at the same level",
            app.game.status is GameStatus.READY and app.session.level is level,
        )
        smoke.check(
            "restart button hidden again", not app.restart_button.winfo_ismapped()
        )
        smoke.check(
            "the loss is counted",
            app.session.stats.stats.level(Level.BEGINNER).lost == 1,
        )

    def fill_of(canvas: tk.Canvas, item: int) -> str:
        config = canvas.itemconfigure(item)
        assert config is not None
        return str(config["fill"][-1])

    def replay_checks() -> None:
        window = smoke.replay
        assert window is not None
        if not window.done:
            # The analysis runs in a thread; try again shortly.
            smoke.steps.insert(0, replay_checks)
            return
        moves = window.state.moves
        smoke.check(
            "replay analyzed every move without error",
            window.failure is None and len(window.analyses) == len(moves),
            window.failure,
        )
        flag_moves = [a for a in window.analyses if a.move.kind.value == "flag"]
        smoke.check(
            "replay finds the wrong flag as a bad assumption",
            len(flag_moves) == 1 and flag_moves[0].wrong_flags == (smoke.wrong_flag,),
            [(a.verdict.value, a.wrong_flags) for a in flag_moves],
        )
        window.go(window.state.length - 1)
        window.window.update_idletasks()
        last = window.analyses[-1]
        canvas = window.board_view.canvas
        arrows = [
            i for i in canvas.find_withtag("replay") if str(canvas.type(i)) == "line"
        ]
        smoke.check(
            "the losing move is a guess with a 'should have played' arrow",
            last.verdict.value == "guess"
            and last.suggestion is not None
            and len(arrows) == 1,
            f"{last.verdict.value}, {len(arrows)} arrow(s)",
        )
        text = window.panel.get("1.0", "end")
        smoke.check(
            "replay explains the safe alternative, step by step",
            "You should have played" in text
            and "It was a mine." in text
            and "The proof takes" in text
            and "\n1. " in text,
            text.strip(),
        )
        window.go(window.state.length)
        text = window.panel.get("1.0", "end")
        smoke.check(
            "replay ends with a summary",
            "End of the game." in text
            and "Flags: 1 placed" in text
            and "1 wrong" in text
            and "Losing moves undone: 1." in text
            and "ended on move" in text,
            text.strip(),
        )
        smoke.check("replay gives the clicks against the minimum", "Clicks: " in text)
        canvas = window.board_view.canvas
        # The lost game opened nothing after its first click, so give the
        # heatmap synthetic pauses to draw.
        from game import heat

        window.go(window.state.length - 1)
        opened = list(window.state.revealed)
        window._heat = heat({cell: float(i) for i, cell in enumerate(opened)})
        rect = window.board_view._items[opened[-1]][0]
        window.show_heat.set(True)
        window.refresh()
        window.window.update_idletasks()
        from ui.theme import HEAT_COLORS

        shaded = fill_of(canvas, rect)
        smoke.check(
            "the thinking-time heatmap shades opened cells and shows its legend",
            shaded in HEAT_COLORS and window.legend.winfo_manager() == "pack",
            shaded,
        )
        window.show_heat.set(False)
        window.refresh()
        smoke.check(
            "turning the heatmap off restores the cells and hides the legend",
            fill_of(canvas, rect) == window.theme.opened
            and window.legend.winfo_manager() == "",
        )
        window.go(window.state.length // 2)
        window.show_proof.set(True)
        window.refresh()
        window.window.update_idletasks()
        smoke.check(
            "the proof's run stays level with the player's open cells",
            window.proof_column.winfo_manager() == "pack"
            and len(window._proof.revealed) == len(window.state.revealed)
            and int(window.proof_view.canvas.cget("width")) < int(canvas.cget("width"))
            and window.proof_list.get("1.0", "end").strip() != "",
            (len(window._proof.revealed), len(window.state.revealed)),
        )
        window.go(window.state.length)
        window.refresh()
        smoke.check(
            "at the end the proof's run has opened as many cells as the player",
            len(window._proof.revealed) == len(window.state.revealed),
        )
        window.show_proof.set(False)
        window.refresh()
        smoke.check(
            "turning the proof's run off hides its board",
            window.proof_column.winfo_manager() == "",
        )
        window.go(0)
        window.show_probability.set(True)
        window.refresh()
        window.toggle_play()
        window.toggle_play()
        smoke.check(
            "replay board can show probabilities and play",
            window.board_view.canvas.winfo_exists() == 1,
        )
        window.slider.widget.set(2)
        moved = window.state.position
        window.go(1)
        smoke.check(
            "the replay slider moves the replay and follows the buttons",
            moved == 2 and window.slider.get() == 1,
            (moved, window.slider.get()),
        )
        window.ask_why_not()
        hidden = min(set(window.state.grid.cells()) - window.state.revealed.keys())
        size = window.board_view.cell_size
        x, y = window.state.grid.coords(hidden)
        fake = SimpleNamespace(x=x * size + size // 2, y=y * size + size // 2)
        window._clicked(cast("tk.Event[tk.Canvas]", fake))
        smoke.check("Why not? in replay answers a click", not window.asking)
        answer = window.why_not(hidden)
        smoke.check("its window opens", answer.window.winfo_exists() == 1)
        answer.close()
        # Before the first move nothing is decided.
        window.go(0)
        from game.whynot import Verdict
        from game.whynot import why_not as answer_for
        from solver import KnowledgeState

        board = window.state.board
        state = KnowledgeState(
            window.state.grid, board.mine_count, window.state.revealed
        )
        undecided = [
            c
            for c in sorted(state.unknown)
            if answer_for(state, c).verdict is Verdict.UNDECIDED
        ]
        smoke.check(
            "the position before the first move has an undecided cell", bool(undecided)
        )
        answer = window.why_not(undecided[0])
        smoke.check("an undecided cell shows two layouts", len(answer.views) == 2)
        answer.close()
        thread = window._thread
        window.window.destroy()
        app.root.update()
        thread.join(2.0)
        smoke.check("replay thread stops with the window", not thread.is_alive())

    def expert_size() -> None:
        grid = app.game.grid
        smoke.check("expert board is 30x16", (grid.width, grid.height) == (30, 16))
        same_width_as_board(smoke, "expert")
        app.show_hint()
        smoke.check("expert hint available", app.highlight is not None)
        app.root.update_idletasks()
        size = (app.root.winfo_reqwidth(), app.root.winfo_reqheight())
        if abs(app.dpi - 1.0) < 0.01:
            smoke.check(
                "expert window fits 1366x768 at 100% scaling",
                size[0] <= 1366 and size[1] <= 768,
                f"{size[0]}x{size[1]}",
            )
        else:
            print(f"[SKIP] expert fit check needs 100% scaling (dpi {app.dpi:.2f})")

    def expert_graph() -> None:
        while not app.game.finished:
            app.game.auto_step(time.monotonic())
        smoke.check("expert game auto-solved", app.game.status is GameStatus.WON)
        app.draw()
        app.highlight = None
        windows = len(
            [w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel)]
        )
        graph = app.show_proof_graph()
        after = len(
            [w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel)]
        )
        smoke.check(
            "proof graph window opens", graph is not None and after == windows + 1
        )
        if graph is None:
            return
        generated = app.game.generated
        assert generated is not None
        smoke.check(
            "graph has one node per proof step",
            graph.node_count == generated.proof.step_count,
            graph.node_count,
        )
        last = graph.node_count - 1
        graph.select(last)
        smoke.check(
            "clicking a graph node sets the highlight",
            app.highlight is not None
            and app.highlight.safe | app.highlight.mines
            == generated.proof.steps[last].conclusions,
        )
        smoke.check("the step is explained", bool(smoke.panel()))
        graph.zoom(1.5)
        smoke.check("graph zooms", graph.canvas.bbox("all") is not None)

    def drill_start() -> None:
        from game.training import DRILLS
        from solver import Rule
        from ui.app import LADDER_LABEL, RECOMMENDED_LABEL, TRAINING_MENU

        smoke.check(
            "the Training menu offers drills, the recommendation and the ladder",
            all(
                app.menu_bar.is_enabled(TRAINING_MENU, label)
                for label in (
                    RECOMMENDED_LABEL,
                    LADDER_LABEL,
                    *(d.label for d in DRILLS.values()),
                )
            ),
        )
        app.start_drill(Rule.SUBSET)
        grid = app.game.grid
        smoke.check(
            "a drill starts a small board and names itself",
            (grid.width, grid.height) == (9, 9)
            and app.root.title().endswith(": Subset drill")
            and smoke.panel().startswith("Subset drill: 9 by 9 boards"),
            app.root.title(),
        )
        smoke.click(grid.cell(4, 4))
        smoke.check("drill generation runs in the background", app.session.busy)

    def auto_win() -> None:
        # Solved by the game itself, so not marked as assisted.
        while not app.game.finished:
            app.game.auto_step(time.monotonic())
        app.draw()

    def drill_recorded() -> None:
        auto_win()
        record = list(app.session.stats.history.records())[-1]
        smoke.check(
            "a won drill is recorded under its mode, not in the statistics",
            app.game.status is GameStatus.WON
            and record.mode.key == "drill:Subset"
            and record.level is None,
            record.mode,
        )

    def ladder_start() -> None:
        app.start_ladder()
        state = app.session.stats.ladder.state
        smoke.check(
            "the ladder starts at the current rung",
            app.root.title().endswith(state.current.label)
            and smoke.panel().startswith(state.current.label),
            app.root.title(),
        )
        smoke.rung = state.rung
        grid = app.game.grid
        smoke.click(grid.cell(grid.width // 2, grid.height // 2))

    def ladder_won() -> None:
        auto_win()
        state = app.session.stats.ladder.state
        smoke.check(
            "a won rung moves up the ladder and says so",
            state.rung == smoke.rung + 1 and smoke.panel().startswith("Up to Rung"),
            smoke.panel(),
        )
        app.new_game()
        smoke.check(
            "New Game plays the next rung",
            app.session.stats.mode == state.current.mode
            and app.root.title().endswith(state.current.label),
            app.root.title(),
        )

    def recommended() -> None:
        from game.session import NO_RECOMMENDATION

        before = app.game
        app.start_recommended()
        smoke.check(
            "Recommended starts a drill or explains why not",
            (app.game is not before and app.root.title().endswith(" drill"))
            or (app.game is before and smoke.panel() == NO_RECOMMENDATION),
            smoke.panel(),
        )
        app.new_game(Level.BEGINNER)
        smoke.check("a level leaves training", app.root.title() == app.theme.title)

    def sitting_analyzed() -> None:
        # The analysis runs on a thread of its own; the tick stores it.
        if app.session.skills.sitting.pending:
            smoke.steps.insert(0, sitting_analyzed)
            return
        sitting = app.session.skills.sitting
        full = [r for r in app.session.stats.history.records() if r.full]
        smoke.check(
            "every recorded game is analyzed and stored",
            bool(full) and all(r.analysis is not None for r in full),
            [r.analysis is not None for r in full],
        )
        # Reset clears the history, not the sitting, so compare ids.
        ids = {r.id for r in sitting.records}
        smoke.check(
            "the sitting holds the recorded games",
            {r.id for r in app.session.stats.history.records()} <= ids,
        )

    def sitting_summary() -> None:
        from ui.app import GAME_MENU, SITTING_LABEL

        smoke.check(
            "the Game menu offers the sitting summary",
            app.menu_bar.is_enabled(GAME_MENU, SITTING_LABEL),
        )
        window = app.show_sitting()
        text = window.text.get()
        smoke.check(
            "the sitting summary describes the games and deductions",
            "games in" in text and "Deductions:" in text,
            text,
        )
        smoke.check("its button closes it", window.button.cget("text") == "Close")
        window.close()
        smoke.check("closed", not window.window.winfo_exists())

    def charts_window() -> None:
        from game.charts import HISTORY_CHARTS, RANGES
        from ui.app import CHARTS_LABEL, GAME_MENU
        from ui.charts_window import NO_GAMES, TAG, ChartsWindow

        smoke.check(
            "the Game menu offers the charts",
            app.menu_bar.is_enabled(GAME_MENU, CHARTS_LABEL),
        )

        def drawn(w: ChartsWindow) -> list[str]:
            w.window.update_idletasks()
            items = w.canvas.find_withtag(TAG)
            return [str(w.canvas.type(i)) for i in items]

        records = list(app.session.stats.history.records())
        window = app.show_charts()
        window.window.update()
        kinds = drawn(window)
        smoke.check(
            "the charts window draws lines and points for the history",
            bool(records) and "line" in kinds and "text" in kinds,
            kinds[:6],
        )
        for kind in HISTORY_CHARTS:
            window.kind_var.set(kind.value)
            window.draw()
            smoke.check(
                f"the {kind.value} chart draws something",
                bool(window.canvas.find_withtag(TAG)),
            )
        window.range.set(RANGES[-1][1])
        window.refresh()
        smoke.check("a range change redraws", bool(window.canvas.find_withtag(TAG)))
        if window.mode is not None:
            window.mode.set(window.choices[0].key)
            window.refresh()
            smoke.check("switching mode redraws", bool(drawn(window)))
        window.close()
        smoke.check("the charts window closes", not window.window.winfo_exists())

        empty = ChartsWindow(app.root, app.theme, lambda: [])
        empty.window.update()
        texts = [
            str(cast("Any", empty.canvas).itemcget(i, "text"))
            for i in empty.canvas.find_withtag(TAG)
        ]
        smoke.check(
            "an empty history shows a message instead of charts",
            texts == [NO_GAMES],
            texts,
        )
        empty.close()
        single = ChartsWindow(app.root, app.theme, lambda: records[:1])
        single.window.update()
        smoke.check("one game still draws", bool(drawn(single)))
        single.close()

    def ratings_window() -> None:
        from game.charts import RANGES
        from game.rating import rate
        from solver import Rule
        from ui.chart_canvas import TAG

        records = list(app.session.stats.history.records())
        rated = rate(records).rules
        smoke.check("the analyzed games give some rule a rating", bool(rated))
        window = app.show_stats()
        texts = [w.cget("text") for w in _walk(window) if isinstance(w, tk.Label)]
        smoke.check(
            "Statistics lists a skill rating for every rule",
            "Skill ratings" in texts
            and all(rule.value in texts for rule in Rule)
            and all(r.text in texts for r in rated.values()),
            [t for t in texts if t and t[0].isdigit()][:8],
        )
        button = next(
            w
            for w in _walk(window)
            if isinstance(w, ttk.Button) and w.cget("text") == "Rating chart…"
        )
        button.invoke()
        window.destroy()
        chart = app.show_ratings()
        chart.window.update()
        kinds = [str(chart.canvas.type(i)) for i in chart.canvas.find_withtag(TAG)]
        smoke.check(
            "the rating chart draws a line per rated rule",
            "line" in kinds and len(chart._chart.series) == len(rated),
            kinds[:6],
        )
        chart.range.set(RANGES[-1][1])
        chart.refresh()
        smoke.check(
            "a range change redraws the rating chart",
            bool(chart.canvas.find_withtag(TAG)),
        )
        chart.close()
        smoke.check("the rating chart closes", not chart.window.winfo_exists())
        for child in app.root.winfo_children():
            if isinstance(child, tk.Toplevel) and child.title() == "Skill ratings":
                child.destroy()

    def week_window() -> None:
        from game.weekly import TaskKind
        from ui.app import TRAINING_MENU, WEEK_LABEL
        from ui.lesson_window import LessonWindow
        from ui.week_window import WeekWindow

        smoke.check(
            "the Training menu offers this week's plan",
            app.menu_bar.is_enabled(TRAINING_MENU, WEEK_LABEL),
        )
        window = app.show_week()
        window.window.update()
        plan = window.plan
        kinds = [task.kind for task in plan.tasks]
        texts = [
            w.cget("text") for w in _walk(window.window) if isinstance(w, tk.Label)
        ]
        smoke.check(
            "the week's plan shows its focus, tasks and progress",
            window.heading.get().startswith("Week of")
            and len(plan.focus) == 2
            and all(line in window.focus.get() for line in plan.focus_lines())
            and all(t.text in texts and t.progress in texts for t in plan.tasks)
            and kinds.count(TaskKind.DRILL) == 2
            and kinds[-1] is TaskKind.LEVEL
            and window.summary.get() == plan.summary,
            [window.heading.get(), *(t.text for t in plan.tasks)],
        )
        window.refresh()
        smoke.check(
            "refreshing keeps a button per task",
            [b.cget("text") for b in window.buttons] == [t.action for t in plan.tasks],
        )
        window.close()
        started: list[object] = []
        recorder = WeekWindow(app.root, app.theme, app.week_plan, started.append)
        recorder.buttons[0].invoke()
        smoke.check(
            "a task's button hands the task to the app",
            started == [recorder.plan.tasks[0]],
        )
        recorder.close()
        # Nothing was played before this week, so no lesson was passed.
        lesson = next(t for t in plan.tasks if t.kind is TaskKind.LESSON)
        opened = app.start_task(lesson)
        smoke.check(
            "a lesson task opens its lesson",
            isinstance(opened, LessonWindow)
            and lesson.text == f"Pass {opened.title.get()}",
            lesson.text,
        )
        assert isinstance(opened, LessonWindow)
        opened.close()
        drill = next(t for t in plan.tasks if t.kind is TaskKind.DRILL)
        assert drill.rule is not None
        app.start_task(drill)
        smoke.check(
            "a drill task starts the drill",
            app.root.title().endswith(f": {drill.rule.value} drill"),
            app.root.title(),
        )
        level = plan.tasks[-1]
        app.start_task(level)
        smoke.check(
            "the level task starts a game at its level",
            level.level is not None and app.session.level is level.level,
        )

    def puzzle_find() -> None:
        from ui.app import FIND_LABEL, TRAINING_MENU

        smoke.check(
            "the Training menu offers find the move",
            app.menu_bar.is_enabled(TRAINING_MENU, FIND_LABEL),
        )
        window = app.show_find()
        smoke.puzzle = window
        smoke.steps.insert(0, puzzle_find_dealt)

    def puzzle_find_dealt() -> None:
        from game.puzzles import Stage

        window = smoke.puzzle
        assert window is not None
        if window.runner.stage is Stage.LOADING:
            smoke.steps.insert(0, puzzle_find_dealt)
            return
        runner = window.runner
        smoke.check(
            "find the move deals a missed chance or says there is none",
            runner.stage in (Stage.SHOWING, Stage.EMPTY),
            runner.text()[:60],
        )
        if runner.stage is Stage.SHOWING and runner.puzzle is not None:
            window.pick(min(runner.puzzle.required))
            smoke.check(
                "a provably safe pick solves it",
                runner.result is not None and runner.result.correct,
            )
        window.close()
        smoke.check("the puzzle window closes", not window.window.winfo_exists())

    def puzzle_quiz() -> None:
        from ui.app import QUIZ_LABEL, TRAINING_MENU

        smoke.check(
            "the Training menu offers the flash quiz",
            app.menu_bar.is_enabled(TRAINING_MENU, QUIZ_LABEL),
        )
        smoke.puzzle = app.show_quiz()
        smoke.steps.insert(0, puzzle_quiz_dealt)

    def puzzle_quiz_dealt() -> None:
        from game.practice_log import PuzzleKind
        from game.puzzles import Stage

        window = smoke.puzzle
        assert window is not None
        runner = window.runner
        if runner.stage is Stage.LOADING:
            smoke.steps.insert(0, puzzle_quiz_dealt)
            return
        puzzle = runner.puzzle
        smoke.check(
            "the quiz deals a position with a timer",
            runner.stage is Stage.SHOWING
            and puzzle is not None
            and window.timer.get().endswith("s left"),
            window.timer.get(),
        )
        assert puzzle is not None
        grid = puzzle.position.grid
        size = window.board_view.cell_size
        for cell in sorted(puzzle.required):
            x, y = grid.coords(cell)
            fake = SimpleNamespace(x=x * size + size // 2, y=y * size + size // 2)
            window._clicked(cast("tk.Event[tk.Canvas]", fake))
        smoke.check("clicks pick cells", runner.picked == puzzle.required)
        marks = window.board_view.canvas.find_withtag("puzzle")
        smoke.check("picked cells are marked", len(marks) == len(puzzle.required))
        window.done_button.invoke()
        smoke.check(
            "Done grades the quiz",
            runner.result is not None and runner.result.correct,
            window.text.get()[:60],
        )
        hidden = min(puzzle.position.hidden)
        window.ask_why_not()
        smoke.check("Why not? is offered once graded", window.asking)
        answer = window.why_not(hidden)
        smoke.check("it explains a cell of the puzzle", answer is not None)
        if answer is not None:
            answer.close()
        logged = [a for a in app.practice.attempts() if a.kind is PuzzleKind.QUIZ]
        smoke.check("the attempt is in the practice log", len(logged) == 1)
        assert window.level is not None
        window.level.set(Level.EXPERT)
        window._relevel(Level.EXPERT)
        smoke.steps.insert(0, puzzle_quiz_relevel)

    def puzzle_quiz_relevel() -> None:
        from game.puzzles import Stage

        window = smoke.puzzle
        assert window is not None
        if window.runner.stage is Stage.LOADING:
            smoke.steps.insert(0, puzzle_quiz_relevel)
            return
        puzzle = window.runner.puzzle
        smoke.check(
            "choosing Expert deals an Expert position",
            puzzle is not None and puzzle.position.grid.width == 30,
        )
        window.close()

    def probability_training() -> None:
        from ui.app import ESTIMATE_LABEL, TRAINING_MENU

        smoke.check(
            "the Training menu offers probability training",
            app.menu_bar.is_enabled(TRAINING_MENU, ESTIMATE_LABEL),
        )
        smoke.estimates = app.show_estimates()
        smoke.steps.insert(0, probability_dealt)

    def probability_dealt() -> None:
        from game.practice_log import PuzzleKind
        from game.puzzles import Stage
        from ui.chart_canvas import TAG

        window = smoke.estimates
        assert window is not None
        runner = window.runner
        if runner.stage is Stage.LOADING:
            smoke.steps.insert(0, probability_dealt)
            return
        # About one Beginner board in ten has no undecided cell at the
        # points tried; the player then presses Next, and so does this.
        if runner.stage is Stage.EMPTY and smoke.waits < 5:
            smoke.waits += 1
            window.next()
            smoke.steps.insert(0, probability_dealt)
            return
        smoke.waits = 0
        puzzle = runner.puzzle
        smoke.check(
            "probability training deals an undecided cell",
            runner.stage is Stage.SHOWING
            and puzzle is not None
            and 0 < puzzle.truth < 1,
            runner.text()[:60],
        )
        assert puzzle is not None
        outline = window.board_view.canvas.find_withtag("estimate")
        smoke.check("the asked cell is outlined", len(outline) == 1)
        window.slider.widget.set(30)
        smoke.check(
            "dragging the slider sets the estimate and shows it",
            runner.estimate == 30 and window.shown_estimate.get() == "30 %",
            (runner.estimate, window.shown_estimate.get()),
        )
        window.show_estimate(round(100 * float(puzzle.truth)))
        window.done_button.invoke()
        result = runner.result
        smoke.check(
            "Done grades the slider's estimate",
            result is not None and result.close and runner.stage is Stage.GRADED,
            window.text.get()[:60],
        )
        smoke.check(
            "the slider is locked once graded",
            window.slider.widget.instate(["disabled"])
            and window.done_button.instate(["disabled"]),
        )
        logged = [
            a for a in app.practice.attempts() if a.kind is PuzzleKind.PROBABILITY
        ]
        smoke.check("the estimate is in the practice log", len(logged) == 1)
        calibration = window.show_calibration()
        calibration.window.update()
        kinds = [
            str(calibration.canvas.type(i))
            for i in calibration.canvas.find_withtag(TAG)
        ]
        smoke.check(
            "the calibration chart draws the estimate and the diagonal",
            "oval" in kinds and "line" in kinds,
            kinds[:6],
        )
        smoke.check(
            "the calibration summary counts it",
            calibration.summary.get().startswith("1 estimate,"),
            calibration.summary.get(),
        )
        window.close()
        smoke.check(
            "closing probability training closes its chart",
            not window.window.winfo_exists() and not calibration.window.winfo_exists(),
        )

    def lessons_window() -> None:
        from game.lessons import LESSON_GOAL, LESSONS
        from ui.app import LESSONS_LABEL, TRAINING_MENU

        smoke.check(
            "the Training menu offers the lessons",
            app.menu_bar.is_enabled(TRAINING_MENU, LESSONS_LABEL),
        )
        window = app.show_lessons()
        smoke.lessons = window
        window.window.update()
        smoke.check(
            "the lessons open at Zero and list every rule",
            window.title.get() == "Lesson 1: Zero"
            and window.lessons.size() == len(LESSONS)
            and window.lessons.get(0) == f"1. Zero (0 of {LESSON_GOAL})",
            window.title.get(),
        )
        window.lessons.selection_clear(0, "end")
        window.lessons.selection_set(2)
        window._selected(None)
        smoke.check(
            "choosing a lesson shows its first pattern",
            window.title.get() == "Lesson 3: Subset"
            and window.heading.get().startswith("Pattern 1 of ")
            and window.previous_button.instate(["disabled"]),
            window.heading.get(),
        )
        pattern = window.book.pattern
        grid = pattern.position.grid
        canvas = window.board_view.canvas
        size = window.board_view.cell_size
        smoke.check(
            "the pattern is drawn on a board of its size",
            int(canvas.cget("width")) == grid.width * size
            and not canvas.find_withtag("highlight"),
        )
        window.answer_button.invoke()
        smoke.check(
            "Show answer outlines the conclusion and explains it",
            len(canvas.find_withtag("highlight")) == len(pattern.conclusion)
            and window.explanation.get() == pattern.text
            and window.answer_button.cget("text") == "Hide answer",
            window.explanation.get()[:60],
        )
        window.next_button.invoke()
        smoke.check(
            "Next shows the next pattern with the answer hidden",
            window.heading.get().startswith("Pattern 2 of ")
            and not canvas.find_withtag("highlight"),
            window.heading.get(),
        )
        smoke.puzzle = cast("PuzzleWindow", window.puzzles())
        smoke.steps.insert(0, lesson_puzzle_dealt)

    def lesson_puzzle_dealt() -> None:
        from game.practice_log import PuzzleKind
        from game.puzzles import Stage
        from solver import Rule

        window = smoke.puzzle
        lessons = smoke.lessons
        assert window is not None and lessons is not None
        runner = window.runner
        if runner.stage is Stage.LOADING:
            smoke.steps.insert(0, lesson_puzzle_dealt)
            return
        puzzle = runner.puzzle
        smoke.check(
            "the lesson's puzzles open in the puzzle window",
            window.window.title() == "Lesson puzzles"
            and runner.stage is Stage.SHOWING
            and puzzle is not None
            and puzzle.rule is Rule.SUBSET
            and window.timer.get() == "",
            runner.text()[:60],
        )
        assert puzzle is not None
        for cell in sorted(puzzle.required):
            window.pick(cell)
        window.done_button.invoke()
        smoke.check(
            "Done grades the lesson puzzle",
            runner.result is not None and runner.result.correct,
            window.text.get()[:60],
        )
        logged = [a for a in app.practice.attempts() if a.kind is PuzzleKind.LESSON]
        smoke.check("the lesson attempt is in the practice log", len(logged) == 1)
        window.close()
        lessons.refresh()
        smoke.check(
            "the lesson list counts the solved puzzle",
            lessons.lessons.get(2) == "3. Subset (1 of 5)",
            lessons.lessons.get(2),
        )
        smoke.check(
            "the drill button names the rule's drill",
            lessons.drill_button.cget("text") == "Play the Subset drill",
        )
        lessons.drill()
        smoke.check(
            "it starts the drill in the main window",
            app.root.title().endswith(": Subset drill"),
            app.root.title(),
        )
        lessons.close()

    def puzzle_review() -> None:
        import time

        from game.practice_log import Attempt, PuzzleKind
        from game.review import DAY
        from ui.app import REVIEW_LABEL, TRAINING_MENU

        logged = [a for a in app.practice.attempts() if a.kind is PuzzleKind.QUIZ]
        smoke.check("a position to review is at hand", bool(logged))
        # A find-the-move attempt that missed, more than a day ago.
        app.practice.append(
            Attempt.new(
                kind=PuzzleKind.FIND,
                key="find:smoke:1",
                ended=time.time() - 2 * DAY,
                seconds=3.0,
                position=logged[0].position,
                picked=[],
                found=0,
                missed=1,
                wrong=0,
            )
        )
        smoke.check(
            "the Training menu offers the review",
            app.menu_bar.is_enabled(TRAINING_MENU, REVIEW_LABEL),
        )
        smoke.puzzle = app.show_review()
        smoke.steps.insert(0, puzzle_review_dealt)

    def puzzle_review_dealt() -> None:
        from game.practice_log import PuzzleKind
        from game.puzzles import Stage

        window = smoke.puzzle
        assert window is not None
        runner = window.runner
        if runner.stage is Stage.LOADING:
            smoke.steps.insert(0, puzzle_review_dealt)
            return
        puzzle = runner.puzzle
        smoke.check(
            "the review window is titled Review", window.window.title() == "Review"
        )
        smoke.check(
            "the review deals the missed puzzle",
            runner.stage is Stage.SHOWING
            and puzzle is not None
            and puzzle.key == "find:smoke:1",
            runner.text()[:60],
        )
        assert puzzle is not None
        window.pick(min(puzzle.required))
        smoke.check(
            "a correct answer solves the review",
            runner.result is not None and runner.result.correct,
        )
        reviews = [
            a
            for a in app.practice.attempts()
            if a.kind is PuzzleKind.FIND and a.data.get("review")
        ]
        smoke.check(
            "the answer is logged as a review attempt",
            len(reviews) == 1
            and reviews[0].key == "find:smoke:1"
            and reviews[0].correct,
        )
        window.next()
        smoke.steps.insert(0, puzzle_review_empty)

    def puzzle_review_empty() -> None:
        from game.puzzles import Stage

        window = smoke.puzzle
        assert window is not None
        if window.runner.stage is Stage.LOADING:
            smoke.steps.insert(0, puzzle_review_empty)
            return
        smoke.check(
            "with nothing left due the review says when the next one falls due",
            window.runner.stage is Stage.EMPTY
            and "Nothing is due now" in window.text.get(),
            window.text.get()[:80],
        )
        window.close()

    def quit_summary() -> None:
        app.shutdown()
        shown = app.sitting_window
        smoke.check(
            "quitting shows the sitting summary first",
            shown is not None and not app._closed and shown.window.winfo_exists(),
        )
        assert shown is not None
        smoke.check("its button quits", shown.button.cget("text") == "Quit")
        # Close it without quitting, so the remaining steps can run.
        quit_calls: list[bool] = []
        shown._on_close = lambda: quit_calls.append(True)
        shown.button.invoke()
        smoke.check(
            "closing it finishes quitting",
            quit_calls == [True] and not shown.window.winfo_exists(),
        )

    def preferences() -> None:
        from game import Action, Settings, SettingsStore
        from ui.app import ASSIST_MENU, GAME_MENU, VIEW_MENU
        from ui.menus import DarkMenuBar, NativeMenuBar
        from ui.scaling import ZOOM_LEVELS

        path = app.settings_store.path
        smoke.check(
            "settings live next to the statistics", path.parent == smoke.workdir
        )

        def accelerator(menu: str, entry: str) -> str:
            bar = app.menu_bar
            if isinstance(bar, NativeMenuBar):
                return str(bar.menus[menu].entrycget(entry, "accelerator"))
            assert isinstance(bar, DarkMenuBar)
            return bar.accelerators.get((menu, entry), "")

        prefs = app.show_preferences()
        prefs.window.update()
        smoke.check(
            "Preferences opens once, with a row per action",
            app.show_preferences() is prefs and set(prefs.rows) == set(Action),
        )
        smoke.check(
            "rows show the default keys",
            prefs.rows[Action.HINT].cget("text") == "H"
            and prefs.rows[Action.OPEN_CELL].cget("text") == "Space, Enter",
        )

        # Real Tk events reach the same handlers (Ctrl-click is a right click).
        grid, board = app.game.grid, app.game.board
        assert board is not None
        spot = next(c for c in grid.cells() if c not in app.game.revealed)
        size = app.board_view.cell_size
        x, y = grid.coords(spot)
        px, py = x * size + size // 2, y * size + size // 2
        # Tk numbers the right button 2 on macOS and 3 elsewhere.
        right = 2 if sys.platform == "darwin" else 3
        app.canvas.event_generate(f"<ButtonPress-{right}>", x=px, y=py)
        app.canvas.event_generate(f"<ButtonRelease-{right}>", x=px, y=py)
        right_flag = spot in app.game.flags
        app.canvas.event_generate("<ButtonPress-1>", state=0x4, x=px, y=py)
        app.canvas.event_generate("<ButtonRelease-1>", x=px, y=py)  # Ctrl lifted
        smoke.check(
            "right click and Ctrl-click flag and unflag",
            right_flag and spot not in app.game.flags,
        )
        app.root.focus_force()
        app.root.update()
        overlay = app.show_probability.get()
        app.root.event_generate("<Key>", keysym="p")
        app.root.update()
        smoke.check(
            "a real key press runs its action",
            app.show_probability.get() != overlay,
        )
        app.show_probability.set(overlay)

        # Rebind Hint to J: it takes effect at once.
        app.say("")
        prefs.rows[Action.HINT].invoke()
        smoke.check("a row waits for a key", prefs.capturing is Action.HINT)
        prefs.on_key(SimpleNamespace(keysym="Shift_L", state=0))
        smoke.check("a modifier alone keeps waiting", prefs.capturing is Action.HINT)
        prefs.on_key(SimpleNamespace(keysym="j", state=0))
        smoke.check(
            "the new key is shown and saved",
            prefs.rows[Action.HINT].cget("text") == "J"
            and SettingsStore(path).settings.bindings.keys[Action.HINT] == ("j",),
            prefs.message.get(),
        )
        smoke.key("h")
        smoke.check("the old key no longer works", smoke.panel() == "")
        smoke.key("j")
        smoke.check("the new key works", smoke.panel() != "", smoke.panel())
        smoke.check(
            "the menu shows the new key", accelerator(ASSIST_MENU, "Hint") == "J"
        )

        # A conflict is refused and nothing changes.
        before = app.settings
        prefs.rows[Action.AUTO_STEP].invoke()
        prefs.on_key(SimpleNamespace(keysym="p", state=0))
        smoke.check(
            "a key used by another action is refused",
            "already used" in prefs.message.get()
            and prefs.capturing is Action.AUTO_STEP
            and app.settings == before,
            prefs.message.get(),
        )
        prefs.on_key(SimpleNamespace(keysym="Escape", state=0))
        smoke.check(
            "Escape cancels", prefs.capturing is None and app.settings == before
        )
        prefs.rows[Action.AUTO_STEP].invoke()
        prefs.window.event_generate("<KeyPress-Escape>")
        smoke.check(
            "a real Escape cancels the capture without closing",
            prefs.capturing is None
            and prefs.window.winfo_exists()
            and app.preferences is prefs,
        )

        # A key with a modifier, and the platform's own name for it.
        prefs.rows[Action.SAVE].invoke()
        prefs.on_key(SimpleNamespace(keysym="d", state=app_mod_state()))
        saved = accelerator(GAME_MENU, "Save…")
        smoke.check(
            "a modified key shows as Ctrl or Cmd",
            saved == ("Cmd+D" if sys.platform == "darwin" else "Ctrl+D"),
            saved,
        )

        # Mouse options apply at once.
        safe = next(
            c
            for c in grid.cells()
            if c not in app.game.revealed
            and c not in app.game.flags
            and not board.is_mine(c)
        )
        prefs.mouse_checks["swap_buttons"].invoke()
        smoke.click(safe)
        swapped = safe in app.game.flags and safe not in app.game.revealed
        smoke.click(safe)  # a second left click unflags
        smoke.check(
            "swapped buttons: the left button flags",
            app.mouse.options.swap_buttons
            and swapped
            and safe not in app.game.flags
            and SettingsStore(path).settings.mouse.swap_buttons,
        )
        prefs.mouse_checks["swap_buttons"].invoke()
        prefs.mouse_checks["open_on_release"].invoke()
        app.press(MouseButton.LEFT, smoke.event(safe))
        waiting = safe not in app.game.revealed
        app.release(MouseButton.LEFT, smoke.event(safe))
        smoke.check(
            "open on release: the cell opens when the button comes up",
            app.mouse.options.open_on_release
            and waiting
            and safe in app.game.revealed
            and not app.session.busy,
        )
        prefs.mouse_checks["open_on_release"].invoke()
        prefs.mouse_checks["two_button_chord"].invoke()
        smoke.check(
            "two-button chord is switched on",
            app.mouse.options.two_button_chord
            and SettingsStore(path).settings.mouse.two_button_chord,
        )
        prefs.mouse_checks["two_button_chord"].invoke()

        # Reset brings every default key back, in the menus too.
        prefs.reset_button.invoke()
        smoke.check(
            "reset restores the default keys",
            app.settings.bindings == Settings().bindings
            and accelerator(ASSIST_MENU, "Hint") == "H"
            and prefs.rows[Action.HINT].cget("text") == "H",
        )
        smoke.check(
            "mouse options are off again", app.settings.mouse == Settings().mouse
        )

        # Zoom and the ghost toggle persist.
        app.reset_zoom()
        app.zoom_in()
        smoke.check(
            "zoom is saved",
            SettingsStore(path).settings.zoom == ZOOM_LEVELS[app.zoom_index],
            SettingsStore(path).settings.zoom,
        )
        smoke.check(
            "the View menu shows the zoom keys",
            accelerator(VIEW_MENU, "Zoom In")
            == app.settings.bindings.label(Action.ZOOM_IN),
        )
        app.reset_zoom()
        app.show_ghost.set(True)
        app._ghost_changed()
        smoke.check(
            "the ghost toggle is saved", SettingsStore(path).settings.show_ghost
        )
        app.show_ghost.set(False)
        app._ghost_changed()
        smoke.check(
            "settings return to the defaults",
            SettingsStore(path).settings == Settings(),
        )
        prefs.close()
        smoke.check("closing Preferences", app.preferences is None)

    def marks_and_overlays() -> None:
        from dataclasses import replace

        from game import AssistKind, MouseButton, MoveKind, SettingsStore
        from game.practice import proven_safe
        from ui.theme import WARN_FLAG, WARN_NUMBER

        game, grid = app.game, app.game.grid
        smoke.check("this game starts unassisted", not app.session.stats.assisted)
        hidden = [c for c in grid.cells() if c not in game.revealed]
        spot = hidden[0]
        counter = game.mines_left
        # The M key steps the cursor cell through mark, note and hidden.
        while app.cursor != spot:
            if app.cursor is None:
                app.move_cursor(0, 0)
                continue
            x, y = grid.coords(app.cursor)
            tx, ty = grid.coords(spot)
            app.move_cursor((tx > x) - (tx < x), (ty > y) - (ty < y))

        def border() -> str:
            found = app.canvas.find_withtag("mark")
            return smoke.item(found[0], "outline") if len(found) == 1 else ""

        smoke.key("m")
        marked = spot in game.marks
        symbol = smoke.item(app.board_view._items[spot][1], "text")
        mark_outline = border()
        smoke.key("m")
        noted = spot in game.notes and spot not in game.marks
        note_outline = border()
        smoke.key("m")
        smoke.check(
            "M cycles mark (red-ish border), note (blue-ish border), hidden",
            marked
            and symbol == ""
            and mark_outline == app.theme.mark
            and noted
            and note_outline == app.theme.note
            and spot not in game.marks | game.notes
            and not app.canvas.find_withtag("mark"),
            (symbol, mark_outline, note_outline),
        )
        # The middle button cycles the same way, on the press.
        seen = []
        for _ in range(3):
            app.press(MouseButton.MIDDLE, smoke.event(spot))
            app.release(MouseButton.MIDDLE, smoke.event(spot))
            seen.append((spot in game.marks, spot in game.notes))
        smoke.check(
            "the middle button cycles mark, note, hidden",
            seen == [(True, False), (False, True), (False, False)],
            seen,
        )
        smoke.check(
            "marks and notes are no flags and leave the counter alone",
            game.mines_left == counter and spot not in game.flags,
        )
        kinds = [m.kind for m in game.moves[-4:]]
        smoke.check(
            "marks and notes are recorded as moves",
            kinds == [MoveKind.MARK, MoveKind.UNMARK, MoveKind.NOTE, MoveKind.UNNOTE],
            kinds,
        )
        # With the option on, right-click goes hidden, flag, mark, hidden.
        app.apply_settings(
            replace(app.settings, mouse=replace(app.settings.mouse, cycle_mark=True))
        )
        steps = []
        for _ in range(4):
            smoke.click(spot, RIGHT)
            steps.append((spot in game.flags, spot in game.marks))
        smoke.check(
            "right click cycles hidden, flag, mark, hidden",
            steps == [(True, False), (False, True), (False, False), (True, False)],
            steps,
        )
        smoke.click(spot, RIGHT)
        smoke.click(spot, RIGHT)  # flag, then mark: end hidden again
        app.apply_settings(
            replace(app.settings, mouse=replace(app.settings.mouse, cycle_mark=False))
        )
        smoke.check("the cycle is undone", spot not in game.marks | game.flags)

        # Effective numbers: clue minus adjacent flags, red when negative.
        number = next(
            c
            for c, clue in game.revealed.items()
            if clue > 0
            and sum(1 for n in grid.neighbors(c) if n not in game.revealed) > clue
        )
        around = [n for n in grid.neighbors(number) if n not in game.revealed]
        clue = game.revealed[number]
        label = app.board_view._items[number][1]
        app.flag_cell(around[0])
        smoke.check(
            "numbers show the clue until the option is on",
            smoke.item(label, "text") == str(clue),
        )
        app.show_effective.set(True)
        app._effective_changed()
        smoke.check(
            "effective numbers subtract the adjacent flags and are saved",
            smoke.item(label, "text") == str(clue - 1)
            and SettingsStore(app.settings_store.path).settings.effective_numbers,
            smoke.item(label, "text"),
        )
        app.mark_cell(around[-1])
        smoke.check(
            "marks do not count in effective numbers",
            smoke.item(label, "text") == str(clue - 1),
        )
        app.mark_cell(around[-1])
        for cell in around[1 : clue + 1]:
            app.flag_cell(cell)
        text = smoke.item(label, "text")
        smoke.check(
            "too many flags show a negative number in the warning color",
            text == str(clue - len(around[: clue + 1]))
            and int(text) < 0
            and smoke.item(label, "fill") == app.theme.warning,
            text,
        )

        # The flag check outlines wrong flags and over-flagged numbers.
        smoke.check(
            "no outline while the flag check is off",
            not app.canvas.find_withtag("warning") and not app.session.stats.assisted,
        )
        app.warn_flags.set(True)
        app.draw(keep_highlight=True)
        colors = {smoke.item(i, "outline") for i in app.canvas.find_withtag("warning")}
        smoke.check(
            "an over-flagged number is outlined",
            WARN_NUMBER[0] in colors and app.session.stats.assisted,
            colors,
        )
        for cell in around[: clue + 1]:
            app.flag_cell(cell)  # take the flags away again
        safe = sorted(proven_safe(game) - game.flags)
        app.flag_cell(safe[0])
        outlined = [
            i
            for i in app.canvas.find_withtag("warning")
            if smoke.item(i, "outline") == WARN_FLAG[0]
        ]
        smoke.check(
            "a flag the numbers prove safe is outlined and the game is assisted",
            len(outlined) == 1
            and AssistKind.FLAG_CHECK in app.session.stats.assists
            and app.session.stats.assisted,
            len(outlined),
        )
        app.flag_cell(safe[0])
        smoke.check(
            "removing the flag removes the outline",
            not app.canvas.find_withtag("warning"),
        )
        # Leave the defaults as they were found.
        app.warn_flags.set(False)
        app.show_effective.set(False)
        app._effective_changed()
        smoke.check(
            "the flag check is not saved and the numbers return",
            smoke.item(label, "text") == str(clue)
            and not app.canvas.find_withtag("warning")
            and not game.flags
            and not game.marks,
        )

    def pause_checks() -> None:
        from ui.app import GAME_MENU, PAUSE_LABEL
        from ui.menus import DarkMenuBar, NativeMenuBar

        game = app.game
        autosave = smoke.workdir / "autosave.json"
        smoke.check("a game in progress is autosaved", autosave.is_file())
        button = app.status_bar.pause_button
        smoke.check(
            "Pause is offered during play",
            bool(button.winfo_ismapped()) and button.cget("text") == "Pause",
        )
        opened = dict(game.revealed)
        smoke.key("F3")
        app.root.update()
        smoke.check(
            "the pause key hides the board and stops the clock",
            app.session.paused
            and len(app.canvas.find_all()) == 2
            and "Paused" in app.status.get()
            and button.cget("text") == "Resume"
            and app.paused.get(),
            app.status.get(),
        )
        cover = app.canvas.find_all()[-1]
        smoke.check(
            "the cover says how to resume",
            "press F3 to resume" in smoke.item(cover, "text"),
            smoke.item(cover, "text"),
        )
        hidden = next(c for c in game.grid.cells() if c not in game.revealed)
        smoke.key("f")  # cell actions are ignored while paused
        smoke.click(hidden)
        smoke.check(
            "a click on the cover resumes and plays nothing",
            not app.session.paused
            and dict(game.revealed) == opened
            and not game.flags
            and len(app.canvas.find_all()) >= 2 * game.grid.size,
        )
        button.invoke()
        paused = app.session.paused
        button.invoke()
        smoke.check(
            "the Pause button pauses and resumes",
            paused and not app.session.paused,
        )
        bar = app.menu_bar
        if isinstance(bar, NativeMenuBar):
            key = str(bar.menus[GAME_MENU].entrycget(PAUSE_LABEL, "accelerator"))
        else:
            assert isinstance(bar, DarkMenuBar)
            key = bar.accelerators.get((GAME_MENU, PAUSE_LABEL), "")
        smoke.check("Game > Pause shows its key", key == "F3", key)
        app.paused.set(True)  # what the menu's check item does before calling
        app.toggle_pause()
        smoke.check("Game > Pause pauses", app.session.paused and app.paused.get())
        app.toggle_pause()

        def unmap(widget: tk.Misc) -> None:
            app._on_unmap(cast("tk.Event[tk.Misc]", SimpleNamespace(widget=widget)))

        # Auto-pause, from Preferences.
        prefs = app.show_preferences()
        prefs.pause_check.invoke()
        smoke.check(
            "the pause option is saved",
            app.settings.pause_on_focus_loss,
        )
        unmap(app.canvas)
        smoke.check("a child unmapping does not pause", not app.session.paused)
        unmap(app.root)
        smoke.check("minimizing pauses", app.session.paused)
        app.toggle_pause()
        app.root.focus_force()
        app.root.update()
        app._pause_if_away()
        smoke.check("focus inside the app does not pause", not app.session.paused)
        has_focus = app._has_focus
        app._has_focus = lambda: False  # type: ignore[method-assign]
        app._pause_if_away()
        smoke.check("focus leaving the app pauses", app.session.paused)
        app._has_focus = has_focus  # type: ignore[method-assign]
        app.toggle_pause()
        prefs.pause_check.invoke()
        # The assist question can be turned off; nothing is asked then.
        asked: list[str] = []

        def record(question: str) -> bool:
            asked.append(question)
            return True

        app.ask_assist = record
        prefs.assist_check.invoke()
        smoke.check(
            "with the assist question off, an assist asks nothing",
            not app.settings.confirm_assists
            and app.allow_assist("A hint", before_start=True)
            and not asked,
        )
        prefs.assist_check.invoke()
        smoke.check("the assist question is on again", app.settings.confirm_assists)
        prefs.close()
        smoke.check(
            "the pause option is off again", not app.settings.pause_on_focus_loss
        )
        unmap(app.root)
        smoke.check(
            "with the option off, minimizing does not pause", not app.session.paused
        )

        # Offer the autosave back, as a new run would.
        smoke.autosaved = autosave.read_text(encoding="utf-8")
        smoke.snapshot = (dict(game.revealed), game.flags, "")
        app.new_game()
        smoke.check("a new game removes the autosave", not autosave.exists())
        autosave.write_text(smoke.autosaved, encoding="utf-8")

        def yes(question: str) -> bool:
            smoke.questions.append(question)
            return True

        app.ask_resume = yes
        app.offer_resume()

    def resumed() -> None:
        assert smoke.snapshot is not None
        question = smoke.questions[-1] if smoke.questions else ""
        smoke.check(
            "the unfinished game is offered",
            question.startswith("An unfinished Beginner game: ")
            and "recorded as abandoned" in question,
            question,
        )
        smoke.check(
            "resuming restores the game, not as a loaded one",
            dict(app.game.revealed) == smoke.snapshot[0]
            and app.game.status.value == "playing"
            and not app.session.stats.assists
            and "Game resumed." in smoke.panel(),
            smoke.panel(),
        )
        autosave = smoke.workdir / "autosave.json"
        app.new_game()
        records = len(list(app.session.stats.history.records()))
        autosave.write_text(smoke.autosaved, encoding="utf-8")
        app.ask_resume = lambda _question: False
        app.offer_resume()
        outcomes = [r.outcome.value for r in app.session.stats.history.records()]
        smoke.check(
            "declining records the game as abandoned",
            len(outcomes) == records + 1
            and outcomes[-1] == "abandoned"
            and not autosave.exists(),
            outcomes[-3:],
        )

    def editor_event(cell: int) -> tk.Event[tk.Canvas]:
        editor = smoke.editor
        assert editor is not None
        size = editor.board_view.cell_size
        x, y = editor.editor.grid.coords(cell)
        fake = SimpleNamespace(x=x * size + size // 2, y=y * size + size // 2)
        return cast("tk.Event[tk.Canvas]", fake)

    def wait_for_check(then: Callable[[], None]) -> Callable[[], None]:
        # Run ``then`` once the editor's background check has finished.
        def waiting() -> None:
            editor = smoke.editor
            assert editor is not None
            editor.window.update()
            if editor.editor.checking and smoke.waits < 300:
                smoke.waits += 1
                time.sleep(0.02)
                smoke.steps.insert(0, waiting)
                return
            smoke.waits = 0
            then()

        waiting.__name__ = then.__name__
        return waiting

    def editor_window() -> None:
        from ui.app import EDITOR_LABEL, GAME_MENU

        smoke.check(
            "the Game menu offers the board editor",
            app.menu_bar.is_enabled(GAME_MENU, EDITOR_LABEL),
        )
        window = app.show_editor()
        smoke.editor = window
        window.window.update()
        canvas = window.board_view.canvas
        size = window.board_view.cell_size
        smoke.check(
            "the editor opens on an empty 9 by 9 board",
            int(canvas.cget("width")) == 9 * size
            and window.text.get().startswith("9 by 9, 0 mines. Right-click")
            and window.saved.variable.get() == "No saved boards"
            and window.saved.widget.instate(["disabled"])
            and window.open_button.instate(["disabled"])
            and window.play_button.instate(["disabled"])
            and window.proof_button.instate(["disabled"]),
            window.text.get(),
        )
        window.width.set("5")
        window.height.set("5")
        window.resize()
        # A layout the solver cannot finish (see tests/game/test_custom.py).
        for cell in (2, 10, 12, 14, 19, 22, 24):
            window._left(editor_event(cell))
        window._right(editor_event(4))
        smoke.check(
            "the editor resizes, takes mines and the first click, and checks",
            int(canvas.cget("width")) == 5 * size
            and window.editor.mines == {2, 10, 12, 14, 19, 22, 24}
            and window.editor.first_click == 4
            and window.text.get().startswith("5 by 5, 7 mines."),
            window.text.get(),
        )
        smoke.steps.insert(0, wait_for_check(editor_stuck))

    def editor_stuck() -> None:
        window = smoke.editor
        assert window is not None
        verdict = window.editor.verdict
        canvas = window.board_view.canvas
        # Each stuck cell and the first click is outlined; each mine is a dot.
        outlines = canvas.find_withtag("editor")
        shaded = window.editor.picture().shaded
        rect = window.board_view._items[min(shaded)][0] if shaded else 0
        fill = str(canvas.itemcget(rect, "fill"))  # type: ignore[no-untyped-call]
        smoke.check(
            "a board that needs a guess shows where the solver stops",
            verdict is not None
            and not verdict.no_guess
            and "Not no-guess" in window.text.get()
            and len(outlines) == len(verdict.stuck) + 1 + 7
            and bool(shaded)
            and fill == app.theme.hidden
            and window.play_button.instate(["disabled"])
            and not window.proof_button.instate(["disabled"]),
            window.text.get(),
        )
        window.play()
        smoke.check(
            "Play is refused for it",
            "Only a no-guess board can be played." in window.text.get(),
        )
        window.clear()
        window.width.set("6")
        window.height.set("4")
        window.resize()
        window.toggle_mine(13)
        window.set_first_click(18)
        smoke.steps.insert(0, wait_for_check(editor_no_guess))

    def editor_no_guess() -> None:
        window = smoke.editor
        assert window is not None
        smoke.check(
            "a no-guess board names its highest rule",
            "No-guess. The highest rule it needs is Global (tier 3)"
            in window.text.get()
            and not window.play_button.instate(["disabled"]),
            window.text.get(),
        )
        verdict = window.editor.verdict
        proof = window.show_proof()
        assert proof is not None and verdict is not None
        listbox = next(w for w in _walk(proof) if isinstance(w, tk.Listbox))
        listbox.selection_set(0)
        listbox.event_generate("<<ListboxSelect>>")
        proof.update()
        canvas = window.board_view.canvas
        smoke.check(
            "choosing a proof step outlines it in the editor",
            listbox.size() == len(verdict.proof.steps)
            and bool(canvas.find_withtag("highlight")),
            listbox.get(0),
        )
        proof.destroy()
        window.name.set("Smoke board")
        saved = window.save()
        smoke.check(
            "the board is saved in the library",
            saved
            and app.boards.names == ["Smoke board"]
            and window.saved.get() == "Smoke board"
            and not window.open_button.instate(["disabled"])
            and (smoke.workdir / "boards.json").exists(),
            app.boards.names,
        )
        window.play()
        game = app.game
        start = game.start_cell
        smoke.check(
            "Play starts a custom game that marks its first click",
            game.custom is not None
            and start == 18
            and app.root.title().endswith(": Custom: Smoke board")
            and len(app.canvas.find_withtag("start")) == 1
            and app.session.stats.mode is not None
            and app.session.stats.mode.key == "custom:Smoke board",
            app.root.title(),
        )
        smoke.click(0)
        smoke.check(
            "another cell cannot start it",
            app.game.generated is None and "starts at its first click" in smoke.panel(),
            smoke.panel()[-80:],
        )
        smoke.click(18)

    def custom_recorded() -> None:
        from game import mode_choices

        auto_win()
        record = list(app.session.stats.history.records())[-1]
        choices = [c.label for c in mode_choices(app.session.stats.history.records())]
        smoke.check(
            "a custom game is recorded under its own mode, with its own charts",
            app.game.status is GameStatus.WON
            and record.mode.key == "custom:Smoke board"
            and record.level is None
            and not app.canvas.find_withtag("start")
            and "Custom: Smoke board" in choices,
            choices,
        )
        app.new_game()
        smoke.check(
            "New Game plays the custom board again",
            app.game.custom is not None and app.game.start_cell == 18,
        )
        window = smoke.editor
        assert window is not None
        window.clear()
        window.saved.set("Smoke board")
        window.open_saved()
        smoke.check(
            "a saved board opens in the editor",
            window.width.get() == "6"
            and window.height.get() == "4"
            and window.name.get() == "Smoke board"
            and window.editor.mines == {13},
            window.text.get(),
        )
        window.toggle_mine(0)
        asked: list[str] = []

        def refuse(question: str) -> bool:
            asked.append(question)
            return False

        window._confirm = refuse
        refused = not window.save()
        kept = app.boards.get("Smoke board")
        smoke.check(
            "saving a different board under a taken name asks first",
            refused
            and asked == ["A different board is saved as Smoke board. Replace it?"]
            and kept is not None
            and kept.mines == frozenset({13}),
            asked,
        )
        window.delete()
        smoke.check("Delete removes it from the library", app.boards.names == [])
        window.close()
        app.new_game(Level.BEGINNER)

    def no_chord_on() -> None:
        from ui.app import GAME_MENU, NO_CHORD_LABEL

        smoke.check(
            "Game menu has No chording, off by default",
            app.menu_bar.is_enabled(GAME_MENU, NO_CHORD_LABEL)
            and not app.no_chord.get(),
        )
        app.no_chord.set(True)  # as the menu's check does
        app._no_chord_changed()
        mode = app.session.stats.mode
        smoke.check(
            "No chording starts a Beginner game in its own mode",
            app.session.no_chord
            and app.no_chord.get()
            and mode is not None
            and mode.key == "nochord:beginner"
            and app.root.title().endswith(": Beginner, no chording"),
            app.root.title(),
        )

    def no_chord_played() -> None:
        game, board = app.game, app.game.board
        assert board is not None
        target = None
        for cell, clue in sorted(game.revealed.items()):
            hidden = [n for n in game.grid.neighbors(cell) if n not in game.revealed]
            mines = [n for n in hidden if board.is_mine(n)]
            if clue and mines and len(hidden) > len(mines):
                for mine in mines:
                    smoke.click(mine, RIGHT)
                target = cell
                break
        smoke.check("found a number to try a chord on", target is not None)
        assert target is not None
        before = len(game.revealed)
        smoke.click(target)
        smoke.check(
            "a chord is refused without chording, and the panel says why",
            len(game.revealed) == before and "Chording is off" in smoke.panel(),
            smoke.panel()[-80:],
        )
        auto_win()
        record = list(app.session.stats.history.records())[-1]
        smoke.check(
            "the game is recorded under nochord:beginner, outside the statistics",
            record.mode.key == "nochord:beginner"
            and record.level is None
            and app.session.stats.stats.level(Level.BEGINNER).won == 0,
            record.mode,
        )
        window = app.show_stats()
        texts = [w.cget("text") for w in _walk(window) if isinstance(w, tk.Label)]
        smoke.check(
            "Statistics shows the records of every mode",
            "Records" in texts
            and "Fewest clicks" in texts
            and "Beginner, no chording" in texts
            and "Custom: Smoke board" in texts,
            [t for t in texts if "," in t or ":" in t][:6],
        )
        window.destroy()
        app.no_chord.set(False)
        app._no_chord_changed()
        smoke.check(
            "turning it off plays level games with chording again",
            not app.session.no_chord
            and app.session.chording
            and app.session.stats.mode is not None
            and app.session.stats.mode.key == "level:beginner",
        )

    def hex_on() -> None:
        app.hex_boards.set(True)
        app._hex_changed()
        canvas = app.board_view.canvas
        shapes = [i for i in canvas.find_all() if str(canvas.type(i)) == "polygon"]
        smoke.check(
            "Hex boards starts a hex level game, drawn as hexagons",
            app.session.hex
            and app.game.grid.hex
            and "Beginner, hex" in app.root.title()
            and len(shapes) == app.game.grid.size,
            (app.root.title(), len(shapes)),
        )

    def hex_played() -> None:
        view, grid = app.board_view, app.game.grid
        centers = [view.center(c, grid) for c in grid.cells()]
        hits = [view.cell_at(round(x), round(y), grid) for x, y in centers]
        smoke.check(
            "every hexagon's center maps back to its cell",
            hits == list(grid.cells()),
            [c for c, h in zip(grid.cells(), hits, strict=True) if c != h][:5],
        )
        smoke.check(
            "a point outside every hexagon is no cell",
            view.cell_at(0, 0, grid) is None,
        )
        width = int(app.board_view.canvas.cget("width"))
        smoke.check(
            "the hex canvas is half a cell wider than the columns",
            width == round((grid.width + 0.5) * view.cell_size),
            width,
        )
        game = app.session.game
        while game.status is GameStatus.PLAYING:
            game.auto_step(time.monotonic())
        app.session.update()
        record = app.session.stats.last_record
        smoke.check(
            "a hex win is recorded under its hex mode with a hex board",
            record is not None
            and record.mode.key == "hex:beginner"
            and record.board is not None
            and record.board.hex,
        )
        window = app.show_replay()
        shown = window is not None and any(
            str(window.board_view.canvas.type(i)) == "polygon"
            for i in window.board_view.canvas.find_all()
        )
        smoke.check("replay draws the hex board", shown)
        if window is not None:
            window.window.destroy()

    def hex_off() -> None:
        app.hex_boards.set(False)
        app._hex_changed()
        smoke.check(
            "turning Hex boards off plays square boards again",
            not app.session.hex and not app.game.grid.hex,
        )

    coded: list[object] = []

    def code_window() -> None:
        # The board code window copies this board's code and plays it.
        before = app.game.generated
        assert before is not None
        window = app.show_code()
        code = window.code.get()
        window.copy()
        smoke.check(
            "the board code window shows and copies the board's code",
            code.startswith("MS5-") and app.root.clipboard_get() == code,
            code,
        )
        window.pasted.set("MS5-ZZZZ")
        window.play()
        smoke.check(
            "a mistyped code is refused and the window stays",
            bool(window.window.winfo_exists()) and "mistyped" in smoke.panel(),
            smoke.panel(),
        )
        window.pasted.set(code)
        window.play()
        start = app.game.start_cell
        smoke.check(
            "playing the code starts the same board at its first click",
            not window.window.winfo_exists()
            and start == before.request.first_click
            and app.session.stats.assisted,
            start,
        )
        coded.append(before)
        assert start is not None
        smoke.started = time.perf_counter()
        smoke.click(start)

    def code_played() -> None:
        played = app.game.generated
        before = coded[0]
        smoke.check(
            "the code's game has the coded board",
            played is not None
            and before is not None
            and played.board == getattr(before, "board", None),
        )

    errors: list[str] = []

    def crash_raise() -> None:
        # An error in a Tk callback goes to the crash log and one dialog.
        app.show_error = lambda title, text: errors.append(text)

        def fail() -> None:
            raise RuntimeError("smoke crash")

        app.root.after(0, fail)
        app.root.after(0, fail)

    def crash_logged() -> None:
        log = smoke.workdir / "crash.log"
        text = log.read_text(encoding="utf-8") if log.exists() else ""
        smoke.check(
            "a callback error is written to crash.log",
            text.count("RuntimeError: smoke crash") == 2,
            text[-200:],
        )
        smoke.check(
            "the player is told once, with the log's path",
            len(errors) == 1 and str(log) in errors[0],
            errors,
        )

    smoke.steps = [
        workers,
        crash_raise,
        crash_logged,
        menus,
        scaling,
        save_before_start,
        first_click(Level.BEGINNER),
        generated(Level.BEGINNER),
        assist_question,
        hint,
        why_not_main,
        confirm_risky,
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
        ghost,
        reset_stats,
        first_click(Level.BEGINNER),
        generated(Level.BEGINNER),
        lose,
        replay_checks,
        drill_start,
        drill_recorded,
        ladder_start,
        ladder_won,
        recommended,
        sitting_analyzed,
        sitting_summary,
        charts_window,
        ratings_window,
        puzzle_find,
        puzzle_quiz,
        puzzle_review,
        probability_training,
        lessons_window,
        week_window,
        quit_summary,
        first_click(Level.EXPERT),
        generated(Level.EXPERT),
        expert_size,
        expert_graph,
        keyboard_start,
        keyboard_flag,
        marks_and_overlays,
        preferences,
        first_click(Level.BEGINNER),
        generated(Level.BEGINNER),
        pause_checks,
        resumed,
        editor_window,
        custom_recorded,
        no_chord_on,
        first_click(Level.BEGINNER),
        generated(Level.BEGINNER),
        no_chord_played,
        hex_on,
        first_click(Level.BEGINNER),
        generated(Level.BEGINNER),
        hex_played,
        hex_off,
        first_click(Level.BEGINNER),
        generated(Level.BEGINNER),
        code_window,
        code_played,
    ]


def app_mod_state() -> int:
    """Return the key event state of the platform's main modifier."""
    return 0x8 if sys.platform == "darwin" else 0x4  # Command, or Control


def main() -> int:
    from ui import App

    # A Windows console may not encode every symbol a check prints (such
    # as the safe mark); escape those rather than fail the run.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="backslashreplace")
    with tempfile.TemporaryDirectory() as tmp:
        # Statistics go to a temporary file, never the user's real one.
        app = App(stats_path=Path(tmp) / "stats.json")
        # Steps that are not about the assist question answer it with yes,
        # so no dialog waits for a person.
        app.ask_assist = lambda question: True
        # A losing click that looks like a misclick is kept as a plain loss.
        app.ask_misclick = lambda question: False
        smoke = Smoke(app, Path(tmp))
        build_steps(smoke)
        smoke.run()
        smoke.check("worker pool closed on exit", app.session.generator._pool is None)
    failed = f"{smoke.failures} check(s) failed."
    print(f"\n{'UI smoke test passed.' if smoke.failures == 0 else failed}")
    return 1 if smoke.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
