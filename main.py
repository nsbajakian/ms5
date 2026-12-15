"""
Discreet Minesweeper Proof-First Prototype
Python 3.14+ / Windows 11 / Tkinter

Implements:
- Dark mode UI
- Proof data model
- Zero/Full deduction framework
- First-click-safe board generation
- Solver replay scaffolding
- Probability/explanation hooks

This is a prototype aligned with the attached master plan,
not the complete Milestone 15 system.
"""

from __future__ import annotations

import ctypes
import random
import tkinter as tk
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum
from tkinter import messagebox

GRID_W = 16
GRID_H = 16
MINES = 40
CELL = 28


class Rule(StrEnum):
    ZERO = "Zero"
    FULL = "Full"


@dataclass(slots=True)
class ProofStep:
    rule: str
    inputs: tuple[int, ...]
    outputs: tuple[int, ...]


@dataclass(slots=True)
class Proof:
    steps: list[ProofStep] = field(default_factory=list)


class CellState:
    __slots__ = ("adj", "flagged", "mine", "shown")

    mine: bool
    shown: bool
    flagged: bool
    adj: int

    def __init__(self) -> None:
        self.mine = False
        self.shown = False
        self.flagged = False
        self.adj = 0


class Board:
    def __init__(self, w: int, h: int, mines: int):
        self.w = w
        self.h = h
        self.mine_count = mines
        self.generated = False
        self.cells = [[CellState() for _ in range(w)] for _ in range(h)]

    def neighbors(self, x: int, y: int) -> Iterator[tuple[int, int]]:
        for ny in range(max(0, y - 1), min(self.h, y + 2)):
            for nx in range(max(0, x - 1), min(self.w, x + 2)):
                if nx == x and ny == y:
                    continue
                yield nx, ny

    def generate(self, safe_x: int, safe_y: int) -> None:
        forbidden = {(safe_x, safe_y)}
        forbidden.update(self.neighbors(safe_x, safe_y))

        valid = [
            (x, y)
            for y in range(self.h)
            for x in range(self.w)
            if (x, y) not in forbidden
        ]

        for x, y in random.sample(valid, self.mine_count):
            self.cells[y][x].mine = True

        for y in range(self.h):
            for x in range(self.w):
                self.cells[y][x].adj = sum(
                    self.cells[ny][nx].mine for nx, ny in self.neighbors(x, y)
                )

        self.generated = True


class ProofSolver:
    def __init__(self) -> None:
        self.proof = Proof()

    def replay(self, board: Board) -> Proof:

        self.proof.steps.clear()

        for y in range(board.h):
            for x in range(board.w):
                c = board.cells[y][x]
                if not c.shown:
                    continue

                hidden = []
                flagged = 0

                for nx, ny in board.neighbors(x, y):
                    n = board.cells[ny][nx]
                    if n.flagged:
                        flagged += 1
                    elif not n.shown:
                        hidden.append(ny * board.w + nx)

                remain = c.adj - flagged

                if remain == 0 and hidden:
                    self.proof.steps.append(
                        ProofStep(Rule.ZERO.value, (), tuple(hidden))
                    )
                elif remain == len(hidden) and hidden:
                    self.proof.steps.append(
                        ProofStep(Rule.FULL.value, (), tuple(hidden))
                    )

        return self.proof


def enable_dark_title_bar(root: tk.Tk) -> None:
    try:
        root.update()

        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())

        value = ctypes.c_int(1)

        DWMWA_USE_IMMERSIVE_DARK_MODE = 20

        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd,
            DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(value),
            ctypes.sizeof(value),
        )

        ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0027)

    except Exception:
        pass


class App:
    BG = "#101114"
    CELL_BG = "#1A1D22"
    OPEN_BG = "#262A31"
    FG = "#E6E6E6"

    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("System Monitor")
        self.root.configure(bg=self.BG)
        self.root.resizable(False, False)

        self.board = Board(GRID_W, GRID_H, MINES)
        self.solver = ProofSolver()

        self.canvas = tk.Canvas(
            self.root,
            width=GRID_W * CELL,
            height=GRID_H * CELL,
            bg=self.BG,
            highlightthickness=0,
        )
        self.canvas.pack()

        self.canvas.bind("<Button-1>", self.left_click)
        self.canvas.bind("<Button-3>", self.right_click)

        enable_dark_title_bar(self.root)

        self.draw()

    def flood(self, x: int, y: int) -> None:

        stack = [(x, y)]

        while stack:
            x, y = stack.pop()
            c = self.board.cells[y][x]

            if c.shown or c.flagged:
                continue

            c.shown = True

            if c.adj == 0 and not c.mine:
                for nx, ny in self.board.neighbors(x, y):
                    stack.append((nx, ny))

    def left_click(self, event: tk.Event) -> None:
        x = event.x // CELL
        y = event.y // CELL

        if not (0 <= x < GRID_W and 0 <= y < GRID_H):
            return

        if not self.board.generated:
            self.board.generate(x, y)

        c = self.board.cells[y][x]

        if c.flagged:
            return

        if c.mine:
            messagebox.showerror("Alert", "Process terminated.")
            self.root.destroy()
            return

        self.flood(x, y)
        self.solver.replay(self.board)
        self.draw()

    def right_click(self, event: tk.Event) -> None:
        x = event.x // CELL
        y = event.y // CELL

        if not (0 <= x < GRID_W and 0 <= y < GRID_H):
            return

        c = self.board.cells[y][x]

        if not c.shown:
            c.flagged = not c.flagged

        self.draw()

    def draw(self) -> None:
        self.canvas.delete("all")

        for y in range(GRID_H):
            for x in range(GRID_W):
                c = self.board.cells[y][x]

                x1 = x * CELL
                y1 = y * CELL
                x2 = x1 + CELL
                y2 = y1 + CELL

                fill = self.OPEN_BG if c.shown else self.CELL_BG

                self.canvas.create_rectangle(
                    x1, y1, x2, y2, fill=fill, outline="#333840"
                )

                if c.flagged:
                    self.canvas.create_text(
                        x1 + CELL // 2, y1 + CELL // 2, text="⚑", fill="#FFB347"
                    )
                elif c.shown and c.adj:
                    self.canvas.create_text(
                        x1 + CELL // 2, y1 + CELL // 2, text=str(c.adj), fill=self.FG
                    )

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    App().run()
