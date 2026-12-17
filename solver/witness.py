"""Find a whole mine layout that fits what is known, with one cell fixed.

This answers "why can't this cell be decided?": if one layout with a mine
on the cell and another without both fit every open clue and the mine
count, nothing visible decides it. It is not part of any proof, so it
only needs to be correct, not fast in the worst case; a node budget
bounds the search.

The unknown cells split into the *frontier* (cells some clue talks
about) and the *interior*. The frontier splits further into regions
joined by shared clues, which are independent apart from the mine
count. ``find_layout`` first looks for any model of each region; when
their mine counts already leave a fitting number for the interior, it is
done. Otherwise it finds which counts each region can take, one model
per count, and combines them to fit the mine total.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from .constraint import Constraint, Source
from .enumeration import _cell_order, split_regions
from .knowledge import KnowledgeState

BUDGET = 200_000


class WitnessStatus(StrEnum):
    """How a layout search ended."""

    FOUND = "found"
    IMPOSSIBLE = "impossible"
    GAVE_UP = "gave_up"


@dataclass(frozen=True, slots=True)
class Witness:
    """The result of a layout search.

    ``mines`` is a whole layout (known mines included) when the status
    is ``FOUND``, and None otherwise.
    """

    status: WitnessStatus
    mines: frozenset[int] | None = None


class _Budget:
    """Nodes left for the whole search."""

    def __init__(self, nodes: int) -> None:
        self.nodes = nodes

    def spend(self) -> bool:
        self.nodes -= 1
        return self.nodes >= 0


class _OutOfBudget(Exception):
    """Raised inside a region search when the budget runs out."""


class _Region:
    """Backtracking over one region's cells, stopping at the first model."""

    def __init__(self, constraints: Sequence[Constraint], budget: _Budget) -> None:
        self.order = _cell_order(constraints)
        self.size = len(self.order)
        self._constraints = tuple(constraints)
        position = {cell: i for i, cell in enumerate(self.order)}
        self._touching: list[list[int]] = [[] for _ in self.order]
        for index, constraint in enumerate(constraints):
            for cell in constraint.cells:
                self._touching[position[cell]].append(index)
        self._budget = budget

    def model(self, count: int | None) -> frozenset[int] | None:
        """Find a model, with exactly ``count`` mines if given.

        Raises:
            _OutOfBudget: The budget ran out first.
        """
        need = [c.mines for c in self._constraints]
        left = [c.size for c in self._constraints]
        placed: list[int] = []
        order, touching, budget = self.order, self._touching, self._budget

        def assign(i: int) -> bool:
            if not budget.spend():
                raise _OutOfBudget
            if count is not None and not (
                len(placed) <= count <= len(placed) + len(order) - i
            ):
                return False
            if i == len(order):
                return True
            for mine in (False, True):
                ok = True
                for j in touching[i]:
                    left[j] -= 1
                    need[j] -= mine
                    ok = ok and 0 <= need[j] <= left[j]
                if ok:
                    if mine:
                        placed.append(order[i])
                    if assign(i + 1):
                        return True
                    if mine:
                        placed.pop()
                for j in touching[i]:
                    left[j] += 1
                    need[j] += mine
            return False

        return frozenset(placed) if assign(0) else None


def consistent(state: KnowledgeState, mines: frozenset[int]) -> bool:
    """Check that a layout fits a state.

    Args:
        state: What is known.
        mines: A whole layout.

    Returns:
        True when the layout has the state's mine total, holds its known
        mines, avoids its open and known-safe cells, and gives every open
        cell its clue.
    """
    if len(mines) != state.total_mines or not state.mines <= mines:
        return False
    if mines & (state.revealed.keys() | state.safe):
        return False
    neighbors = state.grid.neighbors
    return all(
        sum(1 for n in neighbors(cell) if n in mines) == clue
        for cell, clue in state.revealed.items()
    )


def find_layout(
    state: KnowledgeState, cell: int, mine: bool, budget: int = BUDGET
) -> Witness:
    """Find a layout that fits a state with one unknown cell fixed.

    Args:
        state: What is known (it must be consistent).
        cell: An unknown cell.
        mine: Whether the cell must hold a mine in the layout.
        budget: Search nodes allowed in all.

    Returns:
        The layout, or why there is none: ``IMPOSSIBLE`` when no layout
        fits, ``GAVE_UP`` when the budget ran out first.

    Raises:
        ValueError: The cell is not unknown.
    """
    if cell not in state.unknown:
        raise ValueError("Only an unknown cell can be fixed")
    constraints = list(state.clue_constraints())
    frontier: frozenset[int] = frozenset().union(*(c.cells for c in constraints))
    # Interior mines go to cells in a fixed shuffled order, so a layout
    # looks natural and the two answers for one cell share it.
    interior = sorted(state.unknown - frontier - {cell})
    random.Random(cell).shuffle(interior)
    fixed = 0
    if cell in frontier:
        constraints.append(Constraint(frozenset({cell}), int(mine), Source.clue(cell)))
    else:
        fixed = int(mine)
    # Mines the frontier must hold so that the rest fit the interior.
    rest = state.remaining_mines - fixed
    low, high = max(0, rest - len(interior)), rest
    nodes = _Budget(budget)
    regions = [_Region(r, nodes) for r in split_regions(constraints)]
    try:
        chosen = _choose(regions, low, high)
    except _OutOfBudget:
        return Witness(WitnessStatus.GAVE_UP)
    if chosen is None:
        return Witness(WitnessStatus.IMPOSSIBLE)
    placed = frozenset().union(*chosen)
    extra = interior[: rest - len(placed)]
    own = {cell} if mine and cell not in frontier else set()
    return Witness(WitnessStatus.FOUND, state.mines | placed | own | set(extra))


def _choose(
    regions: Sequence[_Region], low: int, high: int
) -> list[frozenset[int]] | None:
    # Any model of each region first: usually its count already fits.
    first = [region.model(None) for region in regions]
    if any(model is None for model in first):
        return None
    models = [m for m in first if m is not None]
    if low <= sum(len(m) for m in models) <= high:
        return models
    # Otherwise every count each region can take, one model per count,
    # combined like a knapsack: reachable totals with the models used.
    reachable: dict[int, list[frozenset[int]]] = {0: []}
    for region in regions:
        options = [
            model
            for k in range(region.size + 1)
            if (model := region.model(k)) is not None
        ]
        reachable = {
            total + len(model): [*picked, model]
            for total, picked in reachable.items()
            for model in options
        }
    return next(
        (picked for total, picked in sorted(reachable.items()) if low <= total <= high),
        None,
    )
