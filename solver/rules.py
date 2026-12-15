"""Deduction rules for tiers 0 to 3.

Every rule takes reduced constraints (unknown cells only) and returns
proof steps whose conclusions follow from the listed premises alone.
"""

from __future__ import annotations

from collections.abc import Sequence

from .constraint import Constraint, ContradictionError
from .enumeration import RegionCache, combine, region_cells, split_regions
from .knowledge import KnowledgeState
from .proof import ProofStep, Rule


def trivial_steps(constraints: Sequence[Constraint]) -> list[ProofStep]:
    """Apply the Zero and Full rules.

    Args:
        constraints: Reduced constraints.

    Returns:
        One step per constraint whose cells are all safe or all mines.
    """
    steps: list[ProofStep] = []
    for constraint in constraints:
        if not constraint.cells:
            continue
        if constraint.mines == 0:
            steps.append(ProofStep(Rule.ZERO, (constraint,), safe=constraint.cells))
        elif constraint.mines == constraint.size:
            steps.append(ProofStep(Rule.FULL, (constraint,), mines=constraint.cells))
    return steps


def pair_step(left: Constraint, right: Constraint) -> ProofStep | None:
    """Apply bound reasoning to two overlapping constraints.

    The overlap holds between ``lo`` and ``hi`` mines. That bounds the
    mines in each constraint's exclusive cells; when a bound forces all
    of them safe or all mines, those cells are decided. Subset is the
    case where one side has no exclusive cells.

    Args:
        left: First constraint.
        right: Second constraint.

    Returns:
        A step deciding exclusive cells, or None.

    Raises:
        ContradictionError: The two constraints cannot both hold.
    """
    overlap = left.cells & right.cells
    left_only = left.cells - overlap
    right_only = right.cells - overlap
    if not left_only and not right_only:
        if left.mines != right.mines:
            raise ContradictionError("Identical cells with different totals")
        return None
    if not overlap:
        return None

    lo = max(0, left.mines - len(left_only), right.mines - len(right_only))
    hi = min(len(overlap), left.mines, right.mines)
    if lo > hi:
        raise ContradictionError("Overlapping constraints are inconsistent")

    safe: set[int] = set()
    mines: set[int] = set()
    for side, constraint in ((left_only, left), (right_only, right)):
        if not side:
            continue
        if constraint.mines - lo == 0:
            safe |= side
        elif constraint.mines - hi == len(side):
            mines |= side
    if not safe and not mines:
        return None
    rule = Rule.SUBSET if not left_only or not right_only else Rule.OVERLAP
    return ProofStep(rule, (left, right), frozenset(safe), frozenset(mines))


def pair_steps(constraints: Sequence[Constraint]) -> list[ProofStep]:
    """Apply the pair rule to every unordered pair sharing a cell.

    Args:
        constraints: Reduced constraints.

    Returns:
        Steps in deterministic order.
    """
    by_cell: dict[int, list[int]] = {}
    for index, constraint in enumerate(constraints):
        for cell in constraint.cells:
            by_cell.setdefault(cell, []).append(index)

    steps: list[ProofStep] = []
    for i, left in enumerate(constraints):
        partners = sorted({j for c in left.cells for j in by_cell[c] if j > i})
        for j in partners:
            step = pair_step(left, constraints[j])
            if step is not None:
                steps.append(step)
    return steps


def region_steps(
    constraints: Sequence[Constraint], cache: RegionCache, region_cap: int
) -> list[ProofStep]:
    """Apply local enumeration (T2) to every region within the cap.

    Args:
        constraints: Reduced clue constraints.
        cache: Region-table cache.
        region_cap: Largest region (in cells) to enumerate.

    Returns:
        One step per region with cells fixed in every model.
    """
    steps: list[ProofStep] = []
    for region in split_regions(constraints):
        if len(region_cells(region)) > region_cap:
            continue
        safe, mines = cache.table(region).fixed_cells()
        if safe or mines:
            steps.append(ProofStep(Rule.REGION, region, safe, mines))
    return steps


def global_steps(
    state: KnowledgeState,
    constraints: Sequence[Constraint],
    cache: RegionCache,
    region_cap: int,
) -> list[ProofStep]:
    """Apply the global mine count (T3) across all regions.

    Requires every region to be within the cap, since the count couples
    them all.

    Args:
        state: Current knowledge (for unknown cells and remaining mines).
        constraints: Reduced clue constraints.
        cache: Region-table cache.
        region_cap: Largest region (in cells) to enumerate.

    Returns:
        A single step deciding every forced cell, or nothing.
    """
    regions = split_regions(constraints)
    if any(len(region_cells(r)) > region_cap for r in regions):
        return []
    tables = [cache.table(region) for region in regions]
    frontier = frozenset().union(*(region_cells(r) for r in regions))
    distribution = combine(tables, state.unknown - frontier, state.remaining_mines)
    total = distribution.total
    safe = {c for c, w in distribution.mine_weight.items() if w == 0}
    mines = {c for c, w in distribution.mine_weight.items() if w == total}
    if distribution.off_weight == 0:
        safe |= distribution.off_cells
    elif distribution.off_weight == total:
        mines |= distribution.off_cells
    if not safe and not mines:
        return []
    premises = (*constraints, state.global_constraint())
    return [ProofStep(Rule.GLOBAL, premises, frozenset(safe), frozenset(mines))]
