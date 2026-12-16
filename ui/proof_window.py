"""A window listing a published proof step by step."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from analysis import Explanation, explain
from board import Grid
from solver import Proof

from .darkmode import enable_dark_title_bar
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
        theme: Colours.
        grid: Board geometry.
        proof: Proof to list.
        on_select: Called with a step's explanation when it is selected.

    Returns:
        The new window. 
    """
    explanations = [explain(step, grid) for step in proof.steps]
    window = tk.Toplevel(root)
    window.title("Proof")
    window.configure(bg=theme.background)
    enable_dark_title_bar(window)
    listbox = tk.Listbox(
        window,
        width=60,
        height=24,
        bg=theme.hidden,
        fg=theme.text,
        selectbackground=theme.opened,
    )
    for index, (step, item) in enumerate(
        zip(proof.steps, explanations, strict=True), start=1
    ):
        decided = len(item.safe) + len(item.mines)
        listbox.insert(
            "end",
            f"{index:>3}. T{step.tier} {item.rule.value:<8} decides {decided} cell(s)",
        )
    tk.Button(
        window,
        text="Show as graph",
        command=lambda: ProofGraphWindow(root, theme, grid, proof, on_select),
    ).pack(anchor="w", padx=8, pady=(8, 0))
    listbox.pack(fill="both", expand=True, padx=8, pady=8)

    def selected(_event: object) -> None:
        chosen = listbox.curselection()  # type: ignore[no-untyped-call]  # untyped in typeshed
        if chosen:
            on_select(explanations[chosen[0]])

    listbox.bind("<<ListboxSelect>>", selected)
    return window
