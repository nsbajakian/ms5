"""Numba-accelerated layout scoring for the generator's local search.

``FastSolver.score`` replays exactly what ``Solver.solve`` does with an
oracle (lowest tier first, the same rules, the same in-round filtering of
already-known conclusions and the same region cap) but records only what
the generator scores: cells decided, steps per rule and the final status
of every cell. It builds no proof. The Python ``Solver``
stays the source of truth: the generator re-solves the chosen layout with
it and the ``ProofChecker`` verifies the result.

Parity with ``Solver`` is enforced by property tests. Run with
``NUMBA_DISABLE_JIT=1`` and the module executes as plain Python, which is
how CI measures its coverage.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, cast

import numba
import numpy as np
import numpy.typing as npt

from board import Grid

from .proof import RULE_TIERS, Rule, Tier

IntArray = npt.NDArray[np.int64]
BoolArray = npt.NDArray[np.bool_]

# Cell status codes returned by the kernel.
INTERIOR = 0  # unknown, no opened neighbor
FRONTIER = 1  # unknown, next to an opened cell
OPENED = 2
MINE = 3


def _jit[F: Callable[..., Any]](func: F) -> F:
    # nogil: scoring releases the GIL, so attempts can run on threads.
    return cast(F, numba.njit(cache=True, nogil=True)(func))


@_jit
def _open(
    cell: int,
    revealed: BoolArray,
    clue: IntArray,
    neighbors: IntArray,
    ncount: IntArray,
    stack: IntArray,
    counters: IntArray,
) -> None:
    # Open a cell and cascade through zeros (the oracle's reveal).
    top = 0
    stack[top] = cell
    top += 1
    while top > 0:
        top -= 1
        current = stack[top]
        if revealed[current]:
            continue
        revealed[current] = True
        counters[0] += 1
        if clue[current] == 0:
            for q in range(ncount[current]):
                other = neighbors[current, q]
                if not revealed[other]:
                    stack[top] = other
                    top += 1


@_jit
def _apply(
    safe: IntArray,
    safe_n: int,
    mines: IntArray,
    mines_n: int,
    revealed: BoolArray,
    known: BoolArray,
    clue: IntArray,
    neighbors: IntArray,
    ncount: IntArray,
    stack: IntArray,
    counters: IntArray,
    keep: IntArray,
) -> bool:
    # Filter conclusions to cells still unknown, then apply them; returns
    # whether anything was left (the Python solver drops empty steps).
    kept = 0
    for x in range(safe_n):
        c = safe[x]
        if not revealed[c] and not known[c]:
            keep[kept] = c
            kept += 1
    kept_safe = kept
    for x in range(mines_n):
        c = mines[x]
        if not revealed[c] and not known[c]:
            keep[kept] = c
            kept += 1
    if kept == 0:
        return False
    for x in range(kept_safe, kept):
        known[keep[x]] = True
        counters[1] += 1
    for x in range(kept_safe):
        _open(keep[x], revealed, clue, neighbors, ncount, stack, counters)
    return True


@_jit
def _enumerate_region(
    region: IntArray,
    region_n: int,
    order: IntArray,
    order_n: int,
    ccells: IntArray,
    csize: IntArray,
    cmines: IntArray,
    bc: IntArray,
    bc_n: IntArray,
    seen_mine: BoolArray,
    seen_safe: BoolArray,
    totals: BoolArray,
) -> None:
    # Enumerate every model of one region by iterative backtracking and
    # record, per cell and mine total k, whether the cell can be a mine or
    # safe in some model with k mines; ``totals[k]`` marks feasible k.
    need = np.zeros(ccells.shape[0], np.int64)
    left = np.zeros(ccells.shape[0], np.int64)
    for r in range(region_n):
        j = region[r]
        need[j] = cmines[j]
        left[j] = csize[j]
    for p in range(order_n):
        cell = order[p]
        for k in range(seen_mine.shape[1]):
            seen_mine[cell, k] = False
            seen_safe[cell, k] = False
    for k in range(totals.shape[0]):
        totals[k] = False

    value = np.zeros(order_n, np.int64)
    trial = np.zeros(order_n, np.int64)
    assigned = np.zeros(order_n, np.bool_)
    placed = 0
    pos = 0
    while pos >= 0:
        if pos == order_n:
            totals[placed] = True
            for p in range(order_n):
                if value[p] == 1:
                    seen_mine[order[p], placed] = True
                else:
                    seen_safe[order[p], placed] = True
            pos -= 1
            continue
        cell = order[pos]
        if assigned[pos]:
            v = value[pos]
            for e in range(bc_n[cell]):
                j = bc[cell, e]
                left[j] += 1
                need[j] += v
            placed -= v
            assigned[pos] = False
        if trial[pos] == 2:
            trial[pos] = 0
            pos -= 1
            continue
        v = trial[pos]
        trial[pos] += 1
        ok = True
        for e in range(bc_n[cell]):
            j = bc[cell, e]
            left[j] -= 1
            need[j] -= v
            if need[j] < 0 or need[j] > left[j]:
                ok = False
        value[pos] = v
        assigned[pos] = True
        placed += v
        if ok:
            pos += 1


@_jit
def _convolve(a: BoolArray, b: BoolArray, out: BoolArray) -> None:
    for i in range(out.shape[0]):
        out[i] = False
    for i in range(a.shape[0]):
        if a[i]:
            for j in range(b.shape[0]):
                if b[j] and i + j < out.shape[0]:
                    out[i + j] = True


@_jit
def _any_in(prefix: IntArray, lo: int, hi: int) -> bool:
    # Whether a boolean array (given as running counts, prefix[i] = number
    # of True entries before i) has a True entry in [lo, hi].
    size = prefix.shape[0] - 1
    lo = max(lo, 0)
    hi = min(hi, size - 1)
    if lo > hi:
        return False
    return bool(prefix[hi + 1] - prefix[lo] > 0)


@_jit
def _solve(
    is_mine: BoolArray,
    neighbors: IntArray,
    ncount: IntArray,
    first_click: int,
    max_tier: int,
    region_cap: int,
) -> tuple[IntArray, IntArray]:
    size = is_mine.shape[0]
    total_mines = 0
    clue = np.zeros(size, np.int64)
    for c in range(size):
        if is_mine[c]:
            total_mines += 1
        for q in range(ncount[c]):
            if is_mine[neighbors[c, q]]:
                clue[c] += 1

    revealed = np.zeros(size, np.bool_)
    known = np.zeros(size, np.bool_)
    stack = np.zeros(size * 9 + 9, np.int64)
    counters = np.zeros(2, np.int64)  # opened cells, proven mines
    # decided, solved, then steps per rule in Rule order: Zero, Full,
    # Subset, Overlap, Region, Global.
    stats = np.zeros(8, np.int64)
    keep = np.zeros(size, np.int64)
    _open(first_click, revealed, clue, neighbors, ncount, stack, counters)

    # Per-round work arrays.
    ccells = np.zeros((size, 8), np.int64)
    csize = np.zeros(size, np.int64)
    cmines = np.zeros(size, np.int64)
    bc = np.zeros((size, 8), np.int64)
    bc_n = np.zeros(size, np.int64)
    tmp = np.zeros(8, np.int64)
    partners = np.zeros(64, np.int64)
    safe = np.zeros(size, np.int64)
    mines = np.zeros(size, np.int64)
    left_only = np.zeros(8, np.int64)
    right_only = np.zeros(8, np.int64)
    parent = np.zeros(size, np.int64)
    owner = np.full(size, -1, np.int64)
    in_region = np.zeros(size, np.int64)
    width = region_cap + 1
    seen_mine = np.zeros((size, width), np.bool_)
    seen_safe = np.zeros((size, width), np.bool_)
    reg_totals = np.zeros((size, width), np.bool_)
    reg_constraints = np.zeros(size, np.int64)
    reg_cells = np.zeros(size, np.int64)
    reg_start = np.zeros(size + 1, np.int64)
    reg_cstart = np.zeros(size + 1, np.int64)
    marked = np.zeros(size, np.bool_)

    while counters[0] + counters[1] < size:
        # Clue constraints of opened cells, ascending by source cell, with
        # duplicates (same cells) merged into the first.
        n = 0
        for c in range(size):
            bc_n[c] = 0
        for cell in range(size):
            if not revealed[cell]:
                continue
            cnt = 0
            known_m = 0
            for q in range(ncount[cell]):
                other = neighbors[cell, q]
                if known[other]:
                    known_m += 1
                elif not revealed[other]:
                    tmp[cnt] = other
                    cnt += 1
            if cnt == 0:
                continue
            m = clue[cell] - known_m
            duplicate = False
            first = tmp[0]
            for e in range(bc_n[first]):
                j = bc[first, e]
                if csize[j] == cnt and cmines[j] == m:
                    same = True
                    for x in range(cnt):
                        if ccells[j, x] != tmp[x]:
                            same = False
                            break
                    if same:
                        duplicate = True
                        break
            if duplicate:
                continue
            for x in range(cnt):
                ccells[n, x] = tmp[x]
                c = tmp[x]
                bc[c, bc_n[c]] = n
                bc_n[c] += 1
            csize[n] = cnt
            cmines[n] = m
            n += 1

        found = False

        # T0: Zero and Full.
        for i in range(n):
            if cmines[i] == 0:
                found = True
                if _apply(
                    ccells[i],
                    csize[i],
                    mines,
                    0,
                    revealed,
                    known,
                    clue,
                    neighbors,
                    ncount,
                    stack,
                    counters,
                    keep,
                ):
                    stats[2] += 1
            elif cmines[i] == csize[i]:
                found = True
                if _apply(
                    safe,
                    0,
                    ccells[i],
                    csize[i],
                    revealed,
                    known,
                    clue,
                    neighbors,
                    ncount,
                    stack,
                    counters,
                    keep,
                ):
                    stats[3] += 1

        # T1: bound reasoning on every unordered overlapping pair.
        if not found and max_tier >= 1:
            for i in range(n):
                pc = 0
                for x in range(csize[i]):
                    c = ccells[i, x]
                    for e in range(bc_n[c]):
                        j = bc[c, e]
                        if j > i:
                            present = False
                            for y in range(pc):
                                if partners[y] == j:
                                    present = True
                                    break
                            if not present:
                                partners[pc] = j
                                pc += 1
                for a in range(1, pc):  # insertion sort
                    key = partners[a]
                    b = a - 1
                    while b >= 0 and partners[b] > key:
                        partners[b + 1] = partners[b]
                        b -= 1
                    partners[b + 1] = key
                for y in range(pc):
                    j = partners[y]
                    lo_n = 0
                    ro_n = 0
                    overlap = 0
                    for x in range(csize[i]):
                        c = ccells[i, x]
                        inside = False
                        for z in range(csize[j]):
                            if ccells[j, z] == c:
                                inside = True
                                break
                        if inside:
                            overlap += 1
                        else:
                            left_only[lo_n] = c
                            lo_n += 1
                    for z in range(csize[j]):
                        c = ccells[j, z]
                        inside = False
                        for x in range(csize[i]):
                            if ccells[i, x] == c:
                                inside = True
                                break
                        if not inside:
                            right_only[ro_n] = c
                            ro_n += 1
                    # Deduplication guarantees distinct cell sets, so at
                    # least one side has exclusive cells.
                    lm = cmines[i]
                    rm = cmines[j]
                    lo = max(0, lm - lo_n, rm - ro_n)
                    hi = min(overlap, lm, rm)
                    safe_n = 0
                    mines_n = 0
                    if lo_n > 0:
                        if lm - lo == 0:
                            for x in range(lo_n):
                                safe[safe_n] = left_only[x]
                                safe_n += 1
                        elif lm - hi == lo_n:
                            for x in range(lo_n):
                                mines[mines_n] = left_only[x]
                                mines_n += 1
                    if ro_n > 0:
                        if rm - lo == 0:
                            for x in range(ro_n):
                                safe[safe_n] = right_only[x]
                                safe_n += 1
                        elif rm - hi == ro_n:
                            for x in range(ro_n):
                                mines[mines_n] = right_only[x]
                                mines_n += 1
                    if safe_n == 0 and mines_n == 0:
                        continue
                    found = True
                    if _apply(
                        safe,
                        safe_n,
                        mines,
                        mines_n,
                        revealed,
                        known,
                        clue,
                        neighbors,
                        ncount,
                        stack,
                        counters,
                        keep,
                    ):
                        if lo_n > 0 and ro_n > 0:
                            stats[5] += 1
                        else:
                            stats[4] += 1

        # Regions (connected components of the constraints) for T2 and T3.
        regions = 0
        over_cap = False
        if not found and max_tier >= 2:
            for i in range(n):
                parent[i] = i
            for i in range(n):
                for x in range(csize[i]):
                    c = ccells[i, x]
                    if owner[c] >= 0:
                        a = i
                        while parent[a] != a:
                            parent[a] = parent[parent[a]]
                            a = parent[a]
                        b = owner[c]
                        while parent[b] != b:
                            parent[b] = parent[parent[b]]
                            b = parent[b]
                        parent[a] = b
                    else:
                        owner[c] = i
            for i in range(n):
                for x in range(csize[i]):
                    owner[ccells[i, x]] = -1
            # Group constraints by root; order regions by smallest cell.
            # Constraint i's smallest cell is ccells[i, 0].
            roots = np.zeros(n, np.int64)
            for i in range(n):
                a = i
                while parent[a] != a:
                    a = parent[a]
                roots[i] = a
            root_min = np.full(n, size, np.int64)
            for i in range(n):
                if ccells[i, 0] < root_min[roots[i]]:
                    root_min[roots[i]] = ccells[i, 0]
            root_order = np.argsort(root_min, kind="mergesort")
            reg_start[0] = 0
            reg_cstart[0] = 0
            for r_index in range(n):
                root = root_order[r_index]
                if root_min[root] == size:
                    break
                # Constraints of this region, ascending.
                cstart = reg_cstart[regions]
                cc = 0
                for i in range(n):
                    if roots[i] == root:
                        reg_constraints[cstart + cc] = i
                        cc += 1
                reg_cstart[regions + 1] = cstart + cc
                # Cells in breadth-first order from the smallest cell.
                start = reg_start[regions]
                count = 0
                reg_cells[start] = root_min[root]
                marked[root_min[root]] = True
                count = 1
                head = 0
                while head < count:
                    cell = reg_cells[start + head]
                    head += 1
                    for e in range(bc_n[cell]):
                        j = bc[cell, e]
                        for x in range(csize[j]):
                            other = ccells[j, x]
                            if not marked[other]:
                                marked[other] = True
                                reg_cells[start + count] = other
                                count += 1
                reg_start[regions + 1] = start + count
                for p in range(count):
                    marked[reg_cells[start + p]] = False
                    in_region[reg_cells[start + p]] = regions + 1
                if count > region_cap:
                    over_cap = True
                else:
                    _enumerate_region(
                        reg_constraints[cstart : cstart + cc],
                        cc,
                        reg_cells[start : start + count],
                        count,
                        ccells,
                        csize,
                        cmines,
                        bc,
                        bc_n,
                        seen_mine,
                        seen_safe,
                        reg_totals[regions],
                    )
                    # T2: cells fixed in every model of the region.
                    safe_n = 0
                    mines_n = 0
                    for p in range(count):
                        cell = reg_cells[start + p]
                        can_mine = False
                        can_safe = False
                        for k in range(width):
                            if seen_mine[cell, k]:
                                can_mine = True
                            if seen_safe[cell, k]:
                                can_safe = True
                        if not can_mine:
                            safe[safe_n] = cell
                            safe_n += 1
                        elif not can_safe:
                            mines[mines_n] = cell
                            mines_n += 1
                    if safe_n > 0 or mines_n > 0:
                        found = True
                        # A cascade from an earlier region can decide every
                        # cell of this step; the solver then drops it.
                        stats[6] += _apply(
                            safe,
                            safe_n,
                            mines,
                            mines_n,
                            revealed,
                            known,
                            clue,
                            neighbors,
                            ncount,
                            stack,
                            counters,
                            keep,
                        )
                regions += 1

        # T3: the global mine count across every region.
        if not found and max_tier >= 3 and not over_cap:
            frontier_n = reg_start[regions]
            span = frontier_n + 1
            prefix = np.zeros((regions + 1, span), np.bool_)
            suffix = np.zeros((regions + 1, span), np.bool_)
            prefix[0, 0] = True
            suffix[regions, 0] = True
            for r in range(regions):
                _convolve(prefix[r], reg_totals[r], prefix[r + 1])
            for r in range(regions - 1, -1, -1):
                _convolve(suffix[r + 1], reg_totals[r], suffix[r])
            off_n = 0
            for c in range(size):
                if not revealed[c] and not known[c] and in_region[c] == 0:
                    off_n += 1
            remaining = total_mines - counters[1]
            low = remaining - off_n  # feasible frontier totals: [low, remaining]
            safe_n = 0
            mines_n = 0
            others = np.zeros(span, np.bool_)
            running = np.zeros(span + 1, np.int64)
            for r in range(regions):
                _convolve(prefix[r], suffix[r + 1], others)
                for t in range(span):
                    running[t + 1] = running[t] + (1 if others[t] else 0)
                for p in range(reg_start[r], reg_start[r + 1]):
                    cell = reg_cells[p]
                    can_mine = False
                    can_safe = False
                    for k in range(width):
                        if seen_mine[cell, k] and _any_in(
                            running, low - k, remaining - k
                        ):
                            can_mine = True
                        if seen_safe[cell, k] and _any_in(
                            running, low - k, remaining - k
                        ):
                            can_safe = True
                    if not can_mine:
                        safe[safe_n] = cell
                        safe_n += 1
                    elif not can_safe:
                        mines[mines_n] = cell
                        mines_n += 1
            if off_n > 0:
                all_none_left = True  # every feasible t leaves 0 off mines
                all_full = True  # every feasible t fills every off cell
                for t in range(span):
                    if prefix[regions, t] and low <= t <= remaining:
                        if t != remaining:
                            all_none_left = False
                        if t != low:
                            all_full = False
                if all_none_left or all_full:
                    for c in range(size):
                        if not revealed[c] and not known[c] and in_region[c] == 0:
                            if all_none_left:
                                safe[safe_n] = c
                                safe_n += 1
                            else:
                                mines[mines_n] = c
                                mines_n += 1
            if safe_n > 0 or mines_n > 0:
                found = True
                # The single T3 step decides only unknown cells, so it is
                # always kept.
                _apply(
                    safe,
                    safe_n,
                    mines,
                    mines_n,
                    revealed,
                    known,
                    clue,
                    neighbors,
                    ncount,
                    stack,
                    counters,
                    keep,
                )
                stats[7] += 1

        for p in range(reg_start[regions]):
            in_region[reg_cells[p]] = 0
        if not found:
            break

    stats[0] = counters[0] + counters[1]
    stats[1] = 1 if stats[0] == size else 0
    status = np.zeros(size, np.int64)
    for c in range(size):
        if revealed[c]:
            status[c] = OPENED
        elif known[c]:
            status[c] = MINE
    for c in range(size):
        if revealed[c]:
            for q in range(ncount[c]):
                other = neighbors[c, q]
                if status[other] == INTERIOR:
                    status[other] = FRONTIER
    return stats, status


@dataclass(frozen=True, slots=True, eq=False)
class FastScore:
    """What the generator scores a layout by.

    ``steps_by_rule`` counts the proof's steps per rule, in ``Rule``
    order. ``status`` holds one of ``INTERIOR``, ``FRONTIER``, ``OPENED``
    or ``MINE`` per cell after solving.
    """

    decided: int
    solved: bool
    steps_by_rule: tuple[int, ...]
    status: IntArray = field(repr=False)

    @property
    def steps_by_tier(self) -> tuple[int, int, int, int]:
        """Return the step counts per tier.

        Returns:
            Steps at T0, T1, T2 and T3.
        """
        tiers = [0, 0, 0, 0]
        for rule, count in zip(Rule, self.steps_by_rule, strict=True):
            tiers[RULE_TIERS[rule]] += count
        return tiers[0], tiers[1], tiers[2], tiers[3]

    def steps_of(self, rule: Rule) -> int:
        """Return the number of steps by one rule.

        Args:
            rule: Deduction rule.

        Returns:
            Its step count.
        """
        return self.steps_by_rule[list(Rule).index(rule)]

    @property
    def unknown(self) -> frozenset[int]:
        """Return the cells left undecided.

        Returns:
            Unknown cells.
        """
        return frozenset(np.flatnonzero(self.status <= FRONTIER).tolist())

    @property
    def frontier(self) -> frozenset[int]:
        """Return undecided cells next to an opened cell.

        Returns:
            Frontier cells.
        """
        return frozenset(np.flatnonzero(self.status == FRONTIER).tolist())


class FastSolver:
    """Score layouts the way ``Solver.solve`` would solve them."""

    def __init__(self, grid: Grid, max_tier: Tier = Tier.T3, region_cap: int = 40):
        """Precompute the neighbor table.

        Args:
            grid: Board geometry.
            max_tier: Highest tier to use.
            region_cap: Largest region (in cells) T2/T3 will enumerate.
        """
        self._grid = grid
        self._max_tier = int(max_tier)
        self._region_cap = region_cap
        self._neighbors = np.zeros((grid.size, 8), np.int64)
        self._ncount = np.zeros(grid.size, np.int64)
        for cell in grid.cells():
            around = grid.neighbors(cell)
            self._ncount[cell] = len(around)
            self._neighbors[cell, : len(around)] = around

    def score(self, mines: Iterable[int], first_click: int) -> FastScore:
        """Solve a layout from its first click and score it.

        Args:
            mines: Mine cells; the first click must be safe.
            first_click: Clicked cell.

        Returns:
            Score.
        """
        is_mine = np.zeros(self._grid.size, np.bool_)
        is_mine[np.fromiter(mines, np.int64)] = True
        stats, status = _solve(
            is_mine,
            self._neighbors,
            self._ncount,
            first_click,
            self._max_tier,
            self._region_cap,
        )
        return FastScore(
            decided=int(stats[0]),
            solved=bool(stats[1]),
            steps_by_rule=tuple(int(n) for n in stats[2:8]),
            status=status,
        )
