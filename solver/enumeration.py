"""Exact region enumeration and global mine-count combination."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import comb
from types import MappingProxyType

from .constraint import Constraint, ContradictionError

RegionKey = frozenset[tuple[frozenset[int], int]]


@dataclass(frozen=True, slots=True)
class RegionTable:
    """Model counts of one connected region, by mine total.

    ``counts[k]`` is the number of models with ``k`` mines.
    ``cell_counts[k][cell]`` is how many of those have a mine on ``cell``.
    """

    cells: tuple[int, ...]
    counts: Mapping[int, int]
    cell_counts: Mapping[int, Mapping[int, int]]
    nodes: int

    @property
    def model_count(self) -> int:
        """Return the number of models over all totals.

        Returns:
            Model count.
        """
        return sum(self.counts.values())

    def fixed_cells(self) -> tuple[frozenset[int], frozenset[int]]:
        """Return cells with the same value in every model.

        Returns:
            ``(safe, mines)``.
        """
        total = self.model_count
        mine_models = {
            cell: sum(by_cell.get(cell, 0) for by_cell in self.cell_counts.values())
            for cell in self.cells
        }
        safe = frozenset(c for c, n in mine_models.items() if n == 0)
        mines = frozenset(c for c, n in mine_models.items() if n == total)
        return safe, mines


def split_regions(constraints: Sequence[Constraint]) -> list[tuple[Constraint, ...]]:
    """Group constraints into regions connected by shared cells.

    Args:
        constraints: Reduced constraints.

    Returns:
        Regions ordered by their smallest cell.
    """
    parent = list(range(len(constraints)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    owner: dict[int, int] = {}
    for index, constraint in enumerate(constraints):
        for cell in constraint.cells:
            if cell in owner:
                parent[find(index)] = find(owner[cell])
            else:
                owner[cell] = index

    groups: dict[int, list[Constraint]] = {}
    for index, constraint in enumerate(constraints):
        if constraint.cells:
            groups.setdefault(find(index), []).append(constraint)
    regions = [tuple(group) for group in groups.values()]
    regions.sort(key=lambda region: min(min(c.cells) for c in region))
    return regions


def region_cells(region: Sequence[Constraint]) -> frozenset[int]:
    """Return every cell of a region.

    Args:
        region: Constraints of one region.

    Returns:
        Union of their cells.
    """
    return frozenset().union(*(c.cells for c in region))


def enumerate_region(region: Sequence[Constraint]) -> RegionTable:
    """Count every model of a region by backtracking.

    Cells are visited in an order that completes constraints early, and
    each assignment is pruned as soon as a constraint can no longer be
    met.

    Args:
        region: Constraints of one connected region.

    Returns:
        Region table.

    Raises:
        ContradictionError: The region has no model.
    """
    order = _cell_order(region)
    position = {cell: i for i, cell in enumerate(order)}
    need = [c.mines for c in region]
    left = [c.size for c in region]
    touching: list[list[int]] = [[] for _ in order]
    for index, constraint in enumerate(region):
        for cell in constraint.cells:
            touching[position[cell]].append(index)

    counts: dict[int, int] = {}
    cell_counts: dict[int, dict[int, int]] = {}
    placed: list[int] = []
    nodes = 0

    def assign(i: int) -> None:
        nonlocal nodes
        nodes += 1
        if i == len(order):
            k = len(placed)
            counts[k] = counts.get(k, 0) + 1
            by_cell = cell_counts.setdefault(k, {})
            for cell in placed:
                by_cell[cell] = by_cell.get(cell, 0) + 1
            return
        cell = order[i]
        indexes = touching[i]
        for mine in (False, True):
            ok = True
            for j in indexes:
                left[j] -= 1
                if mine:
                    need[j] -= 1
                if need[j] < 0 or need[j] > left[j]:
                    ok = False
            if ok:
                if mine:
                    placed.append(cell)
                assign(i + 1)
                if mine:
                    placed.pop()
            for j in indexes:
                left[j] += 1
                if mine:
                    need[j] += 1

    assign(0)
    if not counts:
        raise ContradictionError("Region has no model")
    return RegionTable(
        tuple(order),
        MappingProxyType(counts),
        MappingProxyType({k: MappingProxyType(v) for k, v in cell_counts.items()}),
        nodes,
    )


def _cell_order(region: Sequence[Constraint]) -> list[int]:
    # Breadth-first through shared constraints, starting at the smallest
    # cell, so that constraints close (and prune) as early as possible.
    by_cell: dict[int, list[Constraint]] = {}
    for constraint in region:
        for cell in constraint.cells:
            by_cell.setdefault(cell, []).append(constraint)
    order: list[int] = []
    seen: set[int] = set()
    queue = [min(by_cell)]
    seen.add(queue[0])
    while queue:
        cell = queue.pop(0)
        order.append(cell)
        for constraint in by_cell[cell]:
            for other in sorted(constraint.cells - seen):
                seen.add(other)
                queue.append(other)
    return order


class RegionCache:
    """LRU cache of region tables keyed by provenance-free constraints."""

    def __init__(self, max_entries: int = 4096) -> None:
        """Initialize the cache.

        Args:
            max_entries: Entries kept before evicting the oldest.
        """
        self._entries: OrderedDict[RegionKey, RegionTable] = OrderedDict()
        self._max_entries = max_entries
        self.hits = 0
        self.misses = 0

    def __len__(self) -> int:
        """Return the number of cached tables.

        Returns:
            Entry count.
        """
        return len(self._entries)

    def table(self, region: Sequence[Constraint]) -> RegionTable:
        """Return the table for a region, enumerating on a miss.

        Args:
            region: Constraints of one region.

        Returns:
            Region table.
        """
        key: RegionKey = frozenset(c.key for c in region)
        cached = self._entries.get(key)
        if cached is not None:
            self.hits += 1
            self._entries.move_to_end(key)
            return cached
        self.misses += 1
        table = enumerate_region(region)
        self._entries[key] = table
        if len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)
        return table


@dataclass(frozen=True, slots=True)
class Distribution:
    """Exact mine weights over all unknown cells.

    Probabilities are ``mine_weight[cell] / total`` for frontier cells and
    ``off_weight / total`` for every off-frontier cell.
    """

    total: int
    mine_weight: Mapping[int, int]
    off_cells: frozenset[int]
    off_weight: int


def combine(
    tables: Sequence[RegionTable], off_cells: frozenset[int], remaining: int
) -> Distribution:
    """Combine region tables with the global mine count.

    A configuration with ``t`` frontier mines is weighted by the number of
    ways to place the other ``remaining - t`` mines among the off-frontier
    cells: ``C(U, remaining - t)``.

    Args:
        tables: One table per region.
        off_cells: Unknown cells outside every region.
        remaining: Mines not yet proven.

    Returns:
        Exact weights.

    Raises:
        ContradictionError: No configuration fits the mine count.
    """
    u = len(off_cells)

    def weight(t: int) -> int:
        return comb(u, remaining - t) if 0 <= remaining - t <= u else 0

    def off_mine_weight(t: int) -> int:
        free = remaining - t
        return comb(u - 1, free - 1) if 1 <= free <= u else 0

    count_maps = [dict(table.counts) for table in tables]
    prefix = [{0: 1}]
    for counts in count_maps:
        prefix.append(_convolve(prefix[-1], counts))
    suffix = [{0: 1}]
    for counts in reversed(count_maps):
        suffix.append(_convolve(suffix[-1], counts))
    suffix.reverse()

    everything = prefix[-1]
    total = sum(n * weight(t) for t, n in everything.items())
    if total == 0:
        raise ContradictionError("No configuration fits the mine count")

    mine_weight: dict[int, int] = {}
    for index, table in enumerate(tables):
        others = _convolve(prefix[index], suffix[index + 1])
        for k, by_cell in table.cell_counts.items():
            factor = sum(n * weight(k + t) for t, n in others.items())
            for cell, n in by_cell.items():
                mine_weight[cell] = mine_weight.get(cell, 0) + n * factor
        for cell in table.cells:
            mine_weight.setdefault(cell, 0)
    off_weight = sum(n * off_mine_weight(t) for t, n in everything.items())
    return Distribution(total, MappingProxyType(mine_weight), off_cells, off_weight)


def _convolve(left: Mapping[int, int], right: Mapping[int, int]) -> dict[int, int]:
    result: dict[int, int] = {}
    for a, x in left.items():
        for b, y in right.items():
            result[a + b] = result.get(a + b, 0) + x * y
    return result
