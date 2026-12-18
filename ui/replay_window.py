"""A window that steps through a finished game with the solver's analysis.

The analysis (one probability analysis and one solve per move) runs in a
background thread and fills the window in as it goes, so the board is
usable at once. The window shows the board before each move, outlines
the move, and, for a guess with a provably safe alternative, draws an
arrow to the move that should have been played.
"""

from __future__ import annotations

import threading
import tkinter as tk
from typing import Final

from game import (
    Game,
    MoveAnalysis,
    ProofBoard,
    ReplayAnalyzer,
    ReplayBoard,
    Verdict,
    describe_clicks,
    describe_difference,
    differences,
    heat,
    narrate,
    narrate_summary,
    pauses,
    player_stages,
    proof_stages,
    summarize,
    without_marks,
)
from game.whynot import why_not
from solver import KnowledgeState

from .board_view import BoardView
from .darkmode import enable_dark_title_bar
from .theme import (
    HEAT_COLORS,
    REPLAY_ARROW,
    REPLAY_FATAL,
    REPLAY_FORCED,
    REPLAY_GUESS,
    REPLAY_OPENING,
    Theme,
)
from .whynot_window import WhyNotWindow

NO_DIFFERENCE: Final = "The proof's order and yours do not differ much."
PROOF_CELL_MIN: Final = 8
POLL_MS: Final = 50
PLAY_MS: Final = 700
MARK_TAG: Final = "replay"
VERDICT_COLORS: Final = {
    Verdict.OPENING: REPLAY_OPENING,
    Verdict.FORCED: REPLAY_FORCED,
    Verdict.GUESS: REPLAY_GUESS,
    Verdict.UNKNOWN: REPLAY_GUESS,
    Verdict.RETRACTED: REPLAY_OPENING,
}


class ReplayWindow:
    """Show a finished game move by move, with the solver's verdicts.

    Position ``p`` is the board before move ``p`` (1-based in the text:
    "Move p + 1"); the last position is the finished board.
    """

    def __init__(self, root: tk.Tk, theme: Theme, game: Game, cell_size: int) -> None:
        """Open the window and start the background analysis.

        Args:
            root: Main window.
            theme: Colors.
            game: A finished game that has a complete move record.
            cell_size: Cell edge in pixels.

        Raises:
            ValueError: The game is not finished or has no move record.
        """
        board = game.board
        if board is None or not game.finished or not game.replayable:
            raise ValueError("Only a finished game with a move record can be replayed")
        self.theme = theme
        # Safe marks and notes are a scratchpad: replay leaves them out.
        moves = without_marks(game.moves)
        self.state = ReplayBoard(board, moves)
        # Appended to by the worker thread, read by the UI thread.
        self.analyses: list[MoveAnalysis] = []
        self.failure: str | None = None
        self.done = False
        self._canceled = False
        self._playing = False
        self._shown: tuple[int, bool] = (-1, False)
        self._analyzer = ReplayAnalyzer(board, moves)
        self._clicks = describe_clicks(board, moves)

        self.window = tk.Toplevel(root)
        self.window.title("Replay analysis")
        self.window.configure(bg=theme.background)
        self.show_probability = tk.BooleanVar(value=False, master=self.window)
        self.show_heat = tk.BooleanVar(value=False, master=self.window)
        self.show_proof = tk.BooleanVar(value=False, master=self.window)
        self._heat = heat(pauses(moves))
        generated = game.generated
        assert generated is not None  # a replayable game has started
        stages = proof_stages(board, generated.proof)
        self._proof = ProofBoard(board, stages)
        self._differences = differences(board.grid, player_stages(moves), stages)
        self._build_controls()
        self.body = tk.Frame(self.window, bg=theme.background)
        self.body.pack()
        self.board_view = BoardView(self.body, theme, cell_size)
        self.board_view.canvas.pack_configure(side="left", anchor="n")
        self.board_view.resize(self.state.grid)
        self.board_view.canvas.bind("<Button-1>", self._clicked)
        # "Why not?": the next click on the board asks about that cell.
        self.asking = False
        self._build_proof_column(max(PROOF_CELL_MIN, cell_size // 2))
        self.legend = self._build_legend()
        # A proof can take several steps, so the text scrolls.
        text_frame = tk.Frame(self.window, bg=theme.background)
        text_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.panel = tk.Text(
            text_frame,
            height=12,
            width=60,
            wrap="word",
            bg=theme.hidden,
            fg=theme.text,
            relief="flat",
            padx=6,
            pady=4,
        )
        scroll = tk.Scrollbar(text_frame, command=self.panel.yview)
        self.panel.configure(yscrollcommand=scroll.set, state="disabled")
        scroll.pack(side="right", fill="y")
        self.panel.pack(side="left", fill="both", expand=True)
        self.text_frame = text_frame

        self.window.bind("<Left>", lambda _e: self.step(-1))
        self.window.bind("<Right>", lambda _e: self.step(1))
        self.window.bind("<Home>", lambda _e: self.go(0))
        self.window.bind("<End>", lambda _e: self.go(self.state.length))
        self.window.bind("<space>", lambda _e: self.toggle_play())
        self.window.bind("<Destroy>", self._destroyed)
        enable_dark_title_bar(self.window)

        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()
        self.go(0)
        self.window.after(POLL_MS, self._poll)

    def _build_controls(self) -> None:
        theme = self.theme
        bar = tk.Frame(self.window, bg=theme.background)
        bar.pack(fill="x", padx=8, pady=8)
        for label, command in (
            ("|<", lambda: self.go(0)),
            ("<", lambda: self.step(-1)),
            (">", lambda: self.step(1)),
            (">|", lambda: self.go(self.state.length)),
        ):
            tk.Button(bar, text=label, width=3, command=command).pack(side="left")
        self.play_button = tk.Button(
            bar, text="Play", width=6, command=self.toggle_play
        )
        self.play_button.pack(side="left", padx=(6, 0))
        self.slider = tk.Scale(
            bar,
            from_=0,
            to=self.state.length,
            orient="horizontal",
            showvalue=False,
            length=240,
            bg=theme.background,
            fg=theme.text,
            highlightthickness=0,
            command=lambda value: self.go(int(value)),
        )
        self.slider.pack(side="left", padx=8)
        tk.Checkbutton(
            bar,
            text="Probabilities",
            variable=self.show_probability,
            command=self.refresh,
            bg=theme.background,
            fg=theme.text,
            selectcolor=theme.hidden,
            activebackground=theme.background,
            activeforeground=theme.text,
        ).pack(side="left")
        for label, variable in (
            ("Thinking time", self.show_heat),
            ("Proof's run", self.show_proof),
        ):
            tk.Checkbutton(
                bar,
                text=label,
                variable=variable,
                command=self.refresh,
                bg=theme.background,
                fg=theme.text,
                selectcolor=theme.hidden,
                activebackground=theme.background,
                activeforeground=theme.text,
            ).pack(side="left")
        tk.Button(bar, text="Why not?", command=self.ask_why_not).pack(
            side="left", padx=(6, 0)
        )
        self.status = tk.Label(
            bar, text="", bg=theme.background, fg=theme.text, anchor="e"
        )
        self.status.pack(side="right")

    def ask_why_not(self) -> None:
        """Answer "why not?" for the next cell clicked on the board."""
        self.asking = True
        self.status.configure(text="Click a hidden cell")

    def _clicked(self, event: tk.Event[tk.Canvas]) -> None:
        cell = self.board_view.cell_at(event.x, event.y, self.state.grid)
        if self.asking and cell is not None:
            self.why_not(cell)

    def why_not(self, cell: int) -> WhyNotWindow:
        """Explain a cell of the position shown; replay is never an assist.

        Args:
            cell: The cell asked about.

        Returns:
            The answer's window.
        """
        self.asking = False
        self.status.configure(text="")
        board = self.state.board
        state = KnowledgeState(self.state.grid, board.mine_count, self.state.revealed)
        size = self.board_view.cell_size
        return WhyNotWindow(self.window, self.theme, why_not(state, cell), state, size)

    def _build_proof_column(self, cell_size: int) -> None:
        # The proof's run: a small board and the list of differences,
        # packed beside the main board only while the toggle is on.
        theme = self.theme
        self.proof_column = tk.Frame(self.body, bg=theme.background)
        self.proof_label = tk.Label(
            self.proof_column, text="", bg=theme.background, fg=theme.text
        )
        self.proof_label.pack(anchor="w")
        self.proof_view = BoardView(self.proof_column, theme, cell_size)
        self.proof_view.resize(self._proof.grid)
        self.proof_list = tk.Text(
            self.proof_column,
            height=6,
            width=34,
            wrap="word",
            bg=theme.hidden,
            fg=theme.text,
            relief="flat",
            padx=6,
            pady=4,
        )
        self.proof_list.pack(fill="x", padx=8, pady=(0, 4))
        lines = [describe_difference(d, self._proof.grid) for d in self._differences]
        self.proof_list.insert("1.0", "\n".join(lines) or NO_DIFFERENCE)
        self.proof_list.configure(state="disabled")

    def _build_legend(self) -> tk.Frame:
        # One swatch per level of the heatmap, quick to slow.
        theme = self.theme
        legend = tk.Frame(self.window, bg=theme.background)
        for color, text in zip(HEAT_COLORS, self._heat.legend, strict=True):
            tk.Label(legend, text=text, bg=color, fg="#D0D4DA", padx=4).pack(
                side="left"
            )
        return legend

    # Navigation.

    def go(self, position: int) -> None:
        """Move to a position and redraw.

        Args:
            position: Number of moves already played; clamped to range.
        """
        self.state.show(position)
        if self.slider.get() != self.state.position:
            self.slider.set(self.state.position)
        self.refresh()

    def step(self, delta: int) -> None:
        """Move forward or back by some moves.

        Args:
            delta: Moves to move by; negative goes back.
        """
        self.go(self.state.position + delta)

    def toggle_play(self) -> None:
        """Start or stop stepping forward automatically."""
        self._playing = not self._playing
        self.play_button.configure(text="Pause" if self._playing else "Play")
        if self._playing:
            self._play_tick()

    def _play_tick(self) -> None:
        if not self._playing or self._canceled:
            return
        if self.state.finished:
            self.toggle_play()
            return
        self.step(1)
        self.window.after(PLAY_MS, self._play_tick)

    # Drawing.

    def current(self) -> MoveAnalysis | None:
        """Return the analysis of the move about to be played.

        Returns:
            The analysis, or None at the last position or while the
            background thread has not reached that move yet.
        """
        index = self.state.position
        return self.analyses[index] if index < len(self.analyses) else None

    def refresh(self) -> None:
        """Redraw the board, the move marks and the text."""
        item = self.current()
        odds = item.odds if item is not None and self.show_probability.get() else None
        highlight = item.suggestion.explanation if item and item.suggestion else None
        fills = None
        if self.show_heat.get():
            fills = {
                cell: HEAT_COLORS[level]
                for cell, level in self._heat.levels.items()
                if cell in self.state.revealed
            }
        self.board_view.draw(self.state, odds, highlight, fills=fills)
        self._sync_extras(len(self.state.revealed))
        self._draw_marks(item)
        self._say(self._text(item))
        self._shown = (len(self.analyses), self.done)

    def _sync_extras(self, opened: int) -> None:
        # Show or hide the legend and the proof's column, and bring the
        # proof's board level with the player's share of open cells.
        if self.show_heat.get():
            self.legend.pack(before=self.text_frame, pady=(0, 4))
        else:
            self.legend.pack_forget()
        if not self.show_proof.get():
            self.proof_column.pack_forget()
            return
        self.proof_column.pack(side="left", anchor="n", padx=(0, 8))
        self._proof.show(opened)
        safe = self.state.grid.size - self.state.board.mine_count
        self.proof_label.configure(text=f"The proof's run: {opened} of {safe} cells")
        self.proof_view.draw(self._proof, None, None)

    def _draw_marks(self, item: MoveAnalysis | None) -> None:
        canvas = self.board_view.canvas
        canvas.delete(MARK_TAG)
        if self.state.finished:
            return
        move = self.state.moves[self.state.position]
        color = VERDICT_COLORS[item.verdict] if item is not None else "#8C929A"
        wrong = item.wrong_flags if item is not None else ()
        for cell in dict.fromkeys((*move.targets, *wrong)):
            x1, y1, x2, y2 = self._cell_box(cell)
            canvas.create_rectangle(
                x1 + 1,
                y1 + 1,
                x2 - 1,
                y2 - 1,
                outline=REPLAY_FATAL
                if cell == move.exploded or cell in wrong
                else color,
                width=3,
                tags=(MARK_TAG,),
            )
        if item is not None and item.suggestion is not None:
            sx, sy = self._center(move.cell)
            tx, ty = self._center(item.suggestion.cell)
            canvas.create_line(
                sx,
                sy,
                tx,
                ty,
                fill=REPLAY_ARROW,
                width=4,
                arrow=tk.LAST,
                arrowshape=(14, 16, 6),
                tags=(MARK_TAG,),
            )

    def _cell_box(self, cell: int) -> tuple[int, int, int, int]:
        size = self.board_view.cell_size
        x, y = self.state.grid.coords(cell)
        return x * size, y * size, (x + 1) * size, (y + 1) * size

    def _center(self, cell: int) -> tuple[int, int]:
        x1, y1, x2, y2 = self._cell_box(cell)
        return (x1 + x2) // 2, (y1 + y2) // 2

    def _text(self, item: MoveAnalysis | None) -> str:
        if self.failure is not None:
            return f"The analysis failed: {self.failure}"
        if not self.state.finished:
            if item is None:
                return "Analyzing this move…"
            return narrate(item, self.state.grid)
        if not self.done:
            return "End of the game. Analyzing the remaining moves…"
        text = narrate_summary(summarize(self.analyses))
        return f"End of the game. {text} {self._clicks}".rstrip()

    def _say(self, text: str) -> None:
        self.panel.configure(state="normal")
        self.panel.delete("1.0", "end")
        self.panel.insert("1.0", text)
        self.panel.configure(state="disabled")

    # Background analysis.

    def _work(self) -> None:
        try:
            for item in self._analyzer.analyze_all(lambda: self._canceled):
                self.analyses.append(item)
        except Exception as error:  # reported in the window, not lost in a thread
            self.failure = f"{type(error).__name__}: {error}"
        finally:
            self.done = True

    def _poll(self) -> None:
        if self._canceled:
            return
        count, total = len(self.analyses), self.state.length
        if self.done:
            self.status.configure(text="")
        else:
            self.status.configure(text=f"Analyzing {count}/{total}")
        if (count, self.done) != self._shown:
            self.refresh()
        if not self.done:
            self.window.after(POLL_MS, self._poll)

    def _destroyed(self, event: tk.Event[tk.Misc]) -> None:
        if event.widget is self.window:
            self._canceled = True
