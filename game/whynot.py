"""Why can't a cell be decided yet? Two layouts that both fit.

``why_not`` answers for one cell of what the player can see (open cells
only, as the solver sees them):

- An open cell needs no answer (``OPEN``).
- If the solver's rules decide the cell, it is ``SAFE`` or a ``MINE``,
  with the deduction that does it: asking was a hint.
- Otherwise ``solver.witness`` looks for a whole layout with a mine on
  the cell and one without. When both exist, nothing visible decides the
  cell (``UNDECIDED``), and the two layouts are the counterexample.
- When only one exists, the clues do decide the cell, by a search beyond
  the solver's rules (``SAFE`` or ``MINE`` with no explanation).
- When the search runs out of budget first, the answer is ``UNKNOWN``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from analysis import Explanation, cell_name, explain
from solver import KnowledgeState, Solver
from solver.witness import WitnessStatus, find_layout


class Verdict(StrEnum):
    """What the visible cells say about one cell."""

    OPEN = "open"
    SAFE = "safe"
    MINE = "mine"
    UNDECIDED = "undecided"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class WhyNot:
    """The answer for one cell.

    ``explanation`` is the solver's deduction for a decided cell.
    ``with_mine`` and ``without_mine`` are whole layouts that fit what is
    visible, with and without a mine on the cell, when they were found.
    """

    cell: int
    verdict: Verdict
    explanation: Explanation | None = None
    with_mine: frozenset[int] | None = None
    without_mine: frozenset[int] | None = None

    def text(self, state: KnowledgeState) -> str:
        """Describe the answer in plain language.

        Args:
            state: The state it was worked out for.

        Returns:
            One or two sentences.
        """
        name = cell_name(state.grid, self.cell)
        verdict = self.verdict
        if verdict is Verdict.OPEN:
            return f"{name} is already open."
        if verdict is Verdict.UNDECIDED:
            return (
                f"Nothing you can see decides {name}: both layouts below fit every "
                "open number and the mine count, one with a mine there and one "
                "without."
            )
        if verdict is Verdict.UNKNOWN:
            return f"The search for layouts around {name} took too long to finish."
        kind = "safe" if verdict is Verdict.SAFE else "a mine"
        if self.explanation is not None:
            return f"{name} can be decided: it is {kind}. {self.explanation.text}"
        return (
            f"{name} is {kind} in every layout that fits, but the solver's rules "
            "do not reach it."
        )


def why_not(state: KnowledgeState, cell: int, solver: Solver | None = None) -> WhyNot:
    """Work out why a cell can or cannot be decided.

    Args:
        state: What is visible: open cells and the mine total.
        cell: The cell asked about.
        solver: Solver whose rules count as deciding; a default one if
            omitted.

    Returns:
        The answer.
    """
    if cell in state.revealed:
        return WhyNot(cell, Verdict.OPEN)
    solver = solver if solver is not None else Solver()
    for step in solver.solve(state).steps:
        if cell in step.conclusions:
            verdict = Verdict.SAFE if cell in step.safe else Verdict.MINE
            return WhyNot(cell, verdict, explain(step, state.grid))
    mine = find_layout(state, cell, True)
    safe = find_layout(state, cell, False)
    found = mine.status is WitnessStatus.FOUND, safe.status is WitnessStatus.FOUND
    if WitnessStatus.GAVE_UP in (mine.status, safe.status) and not all(found):
        verdict = Verdict.UNKNOWN
    elif all(found):
        verdict = Verdict.UNDECIDED
    else:
        verdict = Verdict.MINE if found[0] else Verdict.SAFE
    return WhyNot(cell, verdict, None, mine.mines, safe.mines)
