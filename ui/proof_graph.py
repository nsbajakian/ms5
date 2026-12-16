"""A window drawing a published proof as a layered dependency graph."""

from __future__ import annotations

import sys
import tkinter as tk
from collections.abc import Callable

from analysis import Explanation, build_proof_graph, explain, layout_proof_graph
from board import Grid
from solver import Proof

from .darkmode import enable_dark_title_bar
from .theme import Theme

TIER_COLORS = ("#7D8590", "#6CA6FF", "#E0C341", "#FF7A7A")
TIER_NAMES = ("T0 single clue", "T1 two clues", "T2 region", "T3 mine count")
RADIUS = 9
EDGE_COLOR = "#4A505A"
SELECTED_OUTLINE = "#FFFFFF"
ZOOM_STEP = 1.2


class ProofGraphWindow:
    """Scrollable, zoomable drawing of a proof's dependency graph.

    Nodes are proof steps, coloured by tier and laid out top-down: a
    step sits below every step it depends on. Clicking a node calls
    ``on_select`` with that step's explanation, as the proof list does.
    """

    def __init__(
        self,
        root: tk.Tk,
        theme: Theme,
        grid: Grid,
        proof: Proof,
        on_select: Callable[[Explanation], None],
    ) -> None:
        """Open the window and draw the graph.

        Args:
            root: Main window.
            theme: Colours.
            grid: Board geometry.
            proof: Proof to draw.
            on_select: Called with a step's explanation when it is clicked.
        """
        self._proof = proof
        self._grid = grid
        self._on_select = on_select
        self._scale = 1.0
        self.selected: int | None = None
        self.layout = layout_proof_graph(build_proof_graph(proof, grid))

        self.window = tk.Toplevel(root)
        self.window.title("Proof graph")
        self.window.configure(bg=theme.background)
        enable_dark_title_bar(self.window) 
        self._build_legend(theme)

        frame = tk.Frame(self.window, bg=theme.background)
        frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.canvas = tk.Canvas(
            frame,
            width=min(900, int(self.layout.width)),
            height=min(600, int(self.layout.height)),
            bg=theme.hidden,
            highlightthickness=0,
        )
        x_scroll = tk.Scrollbar(frame, orient="horizontal", command=self.canvas.xview)
        y_scroll = tk.Scrollbar(frame, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=x_scroll.set, yscrollcommand=y_scroll.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        self._draw()
        self._bind_zoom()

    @property
    def node_count(self) -> int:
        """Return the number of steps drawn.

        Returns:
            Node count.
        """
        return len(self.layout.nodes)

    def select(self, index: int) -> None:
        """Select a step, as a click on its node does.

        Args:
            index: Proof step index.
        """
        if self.selected is not None:
            self.canvas.itemconfigure(f"node{self.selected}", outline="")
        self.selected = index
        self.canvas.itemconfigure(f"node{index}", outline=SELECTED_OUTLINE, width=3)
        self._on_select(explain(self._proof.steps[index], self._grid))

    def zoom(self, factor: float) -> None:
        """Scale the drawing about the origin.

        Args:
            factor: Scale factor; above 1 zooms in.
        """
        new_scale = min(4.0, max(0.25, self._scale * factor))
        factor = new_scale / self._scale
        self._scale = new_scale
        self.canvas.scale("all", 0, 0, factor, factor)
        self._update_scrollregion()

    def _build_legend(self, theme: Theme) -> None:
        legend = tk.Frame(self.window, bg=theme.background)
        legend.pack(fill="x", padx=8, pady=6)
        for color, name in zip(TIER_COLORS, TIER_NAMES, strict=True):
            swatch = tk.Canvas(
                legend, width=14, height=14, bg=theme.background, highlightthickness=0
            )
            swatch.create_oval(2, 2, 12, 12, fill=color, outline="")
            swatch.pack(side="left")
            tk.Label(legend, text=name, bg=theme.background, fg=theme.text).pack(
                side="left", padx=(2, 12)
            )
        tk.Label(
            legend,
            text="Click a step to show it; Ctrl/Cmd + wheel or +/- to zoom",
            bg=theme.background,
            fg=theme.text,
        ).pack(side="right")

    def _draw(self) -> None:
        canvas = self.canvas
        for edge in self.layout.edges:
            points = [coordinate for point in edge.points for coordinate in point]
            canvas.create_line(*points, fill=EDGE_COLOR, arrow="last", width=1)
        for node in self.layout.nodes:
            tier = self._proof.steps[node.node_id].tier
            item = canvas.create_oval(
                node.x - RADIUS,
                node.y - RADIUS,
                node.x + RADIUS,
                node.y + RADIUS,
                fill=TIER_COLORS[tier],
                outline="",
                tags=("node", f"node{node.node_id}"),
            )
            canvas.tag_bind(item, "<Button-1>", self._clicker(node.node_id))
        self._update_scrollregion()

    def _clicker(self, index: int) -> Callable[[tk.Event[tk.Canvas]], None]:
        def clicked(_event: tk.Event[tk.Canvas]) -> None:
            self.select(index)

        return clicked

    def _update_scrollregion(self) -> None:
        box = self.canvas.bbox("all")
        if box is not None:
            x1, y1, x2, y2 = box
            self.canvas.configure(scrollregion=(x1 - 8, y1 - 8, x2 + 8, y2 + 8))

    def _bind_zoom(self) -> None:
        modifier = "Command" if sys.platform == "darwin" else "Control"

        def wheel(event: tk.Event[tk.Canvas]) -> None:
            self.zoom(ZOOM_STEP if event.delta > 0 else 1 / ZOOM_STEP)

        self.canvas.bind(f"<{modifier}-MouseWheel>", wheel)
        self.canvas.bind(f"<{modifier}-Button-4>", lambda _e: self.zoom(ZOOM_STEP))
        self.canvas.bind(f"<{modifier}-Button-5>", lambda _e: self.zoom(1 / ZOOM_STEP))
        self.window.bind("<plus>", lambda _e: self.zoom(ZOOM_STEP))
        self.window.bind("<equal>", lambda _e: self.zoom(ZOOM_STEP))
        self.window.bind("<minus>", lambda _e: self.zoom(1 / ZOOM_STEP))
