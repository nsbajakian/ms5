"""A window listing a published proof step by step."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from analysis import Explanation, explain
from board import Grid
from solver import Proof

from . import widgets
from .proof_graph import ProofGraphWindow
from .theme import Theme


def open_proof_window(
    root: tk.Tk,
    theme: Theme,
    grid: Grid,
    proof: Proof,
    on_select: Callable[[Explanation], None],
) -> tk.Toplevel:
    """Open a list of the proof's steps.

    Args:
        root: Main window.
        theme: Colors.
        grid: Board geometry.
        proof: Proof to list.
        on_select: Called with a step's explanation when it is selected.

    Returns:
        The new window.
    """
    explanations = [explain(step, grid) for step in proof.steps]
    window = widgets.window(root, theme, "Proof", resizable=True)
    widgets.button_row(
        window,
        theme,
        [
            (
                "Show as graph…",
                lambda: ProofGraphWindow(root, theme, grid, proof, on_select),
            )
        ],
        close=window.destroy,
    )
    holder = widgets.section(window, theme, first=True)
    holder.pack_configure(fill="both", expand=True)
    listbox = widgets.list_box(holder, theme, width=48, height=24)
    widgets.scrolled(listbox)
    for index, (step, item) in enumerate(
        zip(proof.steps, explanations, strict=True), start=1
    ):
        decided = len(item.safe) + len(item.mines)
        listbox.insert(
            "end",
            f"{index:>3}. T{step.tier} {item.rule.value:<8} decides {decided} cell(s)",
        )

    def selected(_event: object) -> None:
        chosen = listbox.curselection()  # type: ignore[no-untyped-call]  # untyped in typeshed
        if chosen:
            on_select(explanations[chosen[0]])

    listbox.bind("<<ListboxSelect>>", selected)
    return window
