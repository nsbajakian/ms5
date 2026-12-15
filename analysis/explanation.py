"""Plain-language explanations built from proof-step premises."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from board import Grid
from solver import Constraint, ProofStep, Rule, SourceKind


@dataclass(frozen=True, slots=True)
class Explanation:
    """A human-readable account of one deduction.

    ``sources`` are the opened cells whose clues the step used;
    ``premise_cells`` are the hidden cells those clues talk about.
    """

    rule: Rule
    text: str
    sources: frozenset[int]
    premise_cells: frozenset[int]
    safe: frozenset[int]
    mines: frozenset[int]


def cell_name(grid: Grid, cell: int) -> str:
    """Name a cell as 1-based ``(column, row)``.

    Args:
        grid: Board geometry.
        cell: Cell id.

    Returns:
        Display name.
    """
    x, y = grid.coords(cell)
    return f"({x + 1}, {y + 1})"


def _names(grid: Grid, cells: Iterable[int]) -> str:
    return ", ".join(cell_name(grid, c) for c in sorted(cells))


def _need(grid: Grid, constraint: Constraint) -> str:
    noun = "mine" if constraint.mines == 1 else "mines"
    where = _names(grid, constraint.cells)
    if constraint.source.kind is SourceKind.GLOBAL:
        return (
            f"{constraint.mines} {noun} remain among the {constraint.size} hidden cells"
        )
    source = cell_name(grid, constraint.source.cell)
    return f"{source} needs {constraint.mines} more {noun} among {where}"


def _verdict(grid: Grid, safe: frozenset[int], mines: frozenset[int]) -> str:
    parts = []
    if safe:
        parts.append(f"{_names(grid, safe)} {'is' if len(safe) == 1 else 'are'} safe")
    if mines:
        parts.append(
            f"{_names(grid, mines)} {'is a mine' if len(mines) == 1 else 'are mines'}"
        )
    return " and ".join(parts) + "."


def explain(step: ProofStep, grid: Grid) -> Explanation:
    """Explain a proof step.

    Args:
        step: Step to explain.
        grid: Board geometry.

    Returns:
        Explanation.
    """
    premises = step.premises
    verdict = _verdict(grid, step.safe, step.mines)
    if step.rule in (Rule.ZERO, Rule.FULL):
        (premise,) = premises
        reason = (
            "it has no mines left to place"
            if step.rule is Rule.ZERO
            else "that cell must be a mine"
            if premise.size == 1
            else "every one of those cells must be a mine"
        )
        text = f"{_need(grid, premise)}, so {reason}: {verdict}"
    elif step.rule in (Rule.SUBSET, Rule.OVERLAP):
        left, right = premises
        shared = left.cells & right.cells
        if step.rule is Rule.SUBSET:
            small, large = (left, right) if left.cells <= right.cells else (right, left)
            extra = large.mines - small.mines
            text = (
                f"{_need(grid, small)}. {_need(grid, large)}. The second group "
                f"contains the first, so the cells outside it hold exactly {extra}: "
                f"{verdict}"
            )
        else:
            text = (
                f"{_need(grid, left)}. {_need(grid, right)}. They share "
                f"{_names(grid, shared)}; counting the mines that can fit in the "
                f"shared cells leaves only one possibility: {verdict}"
            )
    elif step.rule is Rule.REGION:
        cells = step.premise_cells
        text = (
            f"Consider the {len(premises)} clues around the {len(cells)} hidden cells "
            f"{_names(grid, cells)}. In every arrangement of mines that satisfies all "
            f"of them, {verdict[0].lower()}{verdict[1:]}"
        )
    else:
        total = next(p for p in premises if p.source.kind is SourceKind.GLOBAL)
        text = (
            f"{_need(grid, total)}. Combining that count with every clue on the "
            f"board leaves only one possibility: {verdict}"
        )
    sources = frozenset(
        p.source.cell for p in premises if p.source.kind is SourceKind.CLUE
    )
    return Explanation(
        step.rule, text, sources, step.premise_cells, step.safe, step.mines
    )
