"""How a forced move was proven: the chain of steps and its account.

A cell is proven by the first solver step that decides it. That step
relies on the earlier steps that decided cells its premises no longer
mention (a clue counts as less once some of its mines are known), so
the whole proof of a cell is that step and, recursively, the steps it
relied on. ``describe_chain`` tells the chain step by step, with each
step's rule, the common pattern it matches when it has a name, and the
clues it used.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Final

from analysis import cell_name, explain
from board import Grid
from solver import Constraint, KnowledgeState, ProofStep, Rule, Solver, SourceKind

# Longest chain told in full; longer ones keep their last steps.
MAX_TOLD: Final = 20

RULE_IDEAS: Final[Mapping[Rule, str]] = {
    Rule.ZERO: "a satisfied clue: all its mines are found, so its other cells are safe",
    Rule.FULL: "a full clue: it has as many hidden cells as missing mines",
    Rule.SUBSET: "one clue's cells lie inside another's, so the difference is counted",
    Rule.OVERLAP: "two clues share cells, and only one split of mines fits both",
    Rule.REGION: "every arrangement of mines that fits the nearby clues agrees",
    Rule.GLOBAL: "the number of mines left on the board decides it",
}


def _dropped(state: KnowledgeState, premise: Constraint) -> frozenset[int]:
    # Cells the premise would mention had no earlier step decided them.
    if premise.source.kind is SourceKind.CLUE:
        before = state.unknown.intersection(state.grid.neighbors(premise.source.cell))
    else:
        before = state.unknown
    return frozenset(before - premise.cells)


def proof_chain(
    state: KnowledgeState, targets: Iterable[int], solver: Solver
) -> tuple[ProofStep, ...] | None:
    """Find the solver steps that prove some cells, in solving order.

    Args:
        state: What was known before the move (opened cells only).
        targets: Cells to prove.
        solver: Solver whose steps prove the cells.

    Returns:
        The steps that decide the targets and every step they rely on,
        or None if the solver decides some target nowhere.
    """
    steps = solver.solve(state).steps
    decider: dict[int, int] = {}
    for index, step in enumerate(steps):
        for cell in step.conclusions:
            decider.setdefault(cell, index)
    wanted = list(targets)
    if any(cell not in decider for cell in wanted):
        return None
    needed: set[int] = set()
    todo = [decider[cell] for cell in wanted]
    while todo:
        index = todo.pop()
        if index in needed:
            continue
        needed.add(index)
        for premise in steps[index].premises:
            for cell in _dropped(state, premise):
                # Only an earlier step can have decided a dropped cell.
                earlier = decider.get(cell, index)
                if earlier < index:
                    todo.append(earlier)
    return tuple(steps[index] for index in sorted(needed))


def _clue_line(grid: Grid, premise: Constraint, clues: Mapping[int, int]) -> str | None:
    # How many of a clue's mines earlier steps found, when any.
    if premise.source.kind is not SourceKind.CLUE:
        return None
    cell = premise.source.cell
    shown = clues.get(cell, premise.mines)
    known = shown - premise.mines
    if not known:
        return None
    noun = "mine" if known == 1 else "mines"
    return (
        f"{cell_name(grid, cell)} shows {shown}, with {known} {noun} already "
        f"found around it, so it counts as a {premise.mines}."
    )


def pattern_name(step: ProofStep, grid: Grid) -> str | None:
    """Name the common pattern a two-clue step matches.

    Two side-by-side clues compared by Subset or Overlap make the
    patterns players call 1-1, 1-2 and so on, read with each clue's
    remaining mines (a 3 with two mines found counts as a 1). On a hex
    board any two neighboring clues are side by side.

    Args:
        step: The step.
        grid: Board geometry.

    Returns:
        For example ``the 1-2 pattern``, or None when the step is not
        two side-by-side clues.
    """
    if step.rule not in (Rule.SUBSET, Rule.OVERLAP):
        return None
    first, second = step.premises
    if SourceKind.GLOBAL in (first.source.kind, second.source.kind):
        return None
    a, b = (p.source.cell for p in step.premises)
    (x1, y1), (x2, y2) = grid.coords(a), grid.coords(b)
    beside = b in grid.neighbors(a) if grid.hex else abs(x1 - x2) + abs(y1 - y2) == 1
    if not beside:
        return None
    low, high = sorted((first.mines, second.mines))
    return f"the {low}-{high} pattern"


def _lesson(rule: Rule) -> str:
    return f"{rule.value} (Lesson {list(Rule).index(rule) + 1})"


def describe_step(step: ProofStep, grid: Grid, clues: Mapping[int, int]) -> str:
    """Tell one step: its rule, its pattern and the clues it used.

    Args:
        step: The step.
        grid: Board geometry.
        clues: The open cells' numbers.

    Returns:
        A paragraph.
    """
    head = f"{step.rule.value} ({RULE_IDEAS[step.rule]})"
    name = pattern_name(step, grid)
    if name is not None:
        head += f", {name}"
    notes = [_clue_line(grid, premise, clues) for premise in step.premises]
    parts = [f"{head}.", *(note for note in notes if note is not None)]
    parts.append(explain(step, grid).text)
    return " ".join(parts)


def describe_chain(
    chain: Sequence[ProofStep], grid: Grid, clues: Mapping[int, int]
) -> str:
    """Tell a whole proof, one numbered step per line.

    Args:
        chain: The steps, in solving order (from ``proof_chain``).
        grid: Board geometry.
        clues: The open cells' numbers.

    Returns:
        The account: the hardest rule, then the steps.
    """
    hardest = max((step.rule for step in chain), key=list(Rule).index)
    count = len(chain)
    noun = "step" if count == 1 else "steps"
    lines = [f"The proof takes {count} {noun}; its hardest rule is {_lesson(hardest)}."]
    told = chain[-MAX_TOLD:]
    if len(told) < count:
        lines.append(f"(The first {count - len(told)} steps are left out.)")
    start = count - len(told) + 1
    for number, step in enumerate(told, start):
        lines.append(f"{number}. {describe_step(step, grid, clues)}")
    return "\n".join(lines)
