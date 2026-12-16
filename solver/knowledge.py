"""What is known about a board at one moment.

Design: ``KnowledgeState`` is immutable, and every derived fact it caches
is computed when the state is built, never later:

- ``_unknown`` is the set of cells whose status is not yet known.
- ``_active`` is a superset of the opened cells whose clue still matters
  to ``clue_constraints`` (cells with an unknown neighbour). A cell that
  has settled (no unknown neighbour) never becomes active again.

The public constructor validates everything; its ``_active`` is every
opened cell. The ``with_*`` updates validate only the cells that changed
and update ``_unknown`` and ``_active`` incrementally (newly opened
cells join ``_active``). ``clue_constraints`` skips settled cells, and
the solver loop calls ``scan`` once per round and continues from
``narrowed``, a copy whose ``_active`` drops the settled cells.
Narrowing once per round, rather than on every update, keeps the Python
solver at least as fast as before (benchmarked). All fields are
assigned in exactly one place, ``_assign``; attribute assignment from
outside raises, as on a frozen dataclass.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import Any

from board import Grid

from .constraint import Constraint, ContradictionError, Source

_EMPTY: Mapping[int, int] = MappingProxyType({})


class KnowledgeState:
    """Capture what is known about a board at one moment.

    ``revealed`` maps each opened cell to its clue. ``mines`` holds
    proven mines and ``safe`` holds cells proven safe but not opened.
    Instances are immutable; updates return new instances.
    """

    __slots__ = (
        "_active",
        "_unknown",
        "grid",
        "mines",
        "revealed",
        "safe",
        "total_mines",
    )

    grid: Grid
    total_mines: int
    revealed: Mapping[int, int]
    mines: frozenset[int]
    safe: frozenset[int]
    _unknown: frozenset[int]
    _active: frozenset[int]

    def __init__(
        self,
        grid: Grid,
        total_mines: int,
        revealed: Mapping[int, int] = _EMPTY,
        mines: frozenset[int] = frozenset(),
        safe: frozenset[int] = frozenset(),
    ) -> None:
        """Validate and build a state.

        Args:
            grid: Board geometry.
            total_mines: Mines on the whole board.
            revealed: Clue of each opened cell.
            mines: Cells proven to be mines.
            safe: Cells proven safe but not opened.

        Raises:
            ValueError: A cell is out of range, a clue is invalid, or
                the mine total does not fit the grid.
            ContradictionError: A cell is both a mine and safe.
        """
        frozen = MappingProxyType(dict(revealed))
        size = grid.size
        if not 0 <= total_mines <= size:
            raise ValueError("Mine total does not fit the grid")
        for cell, clue in frozen.items():
            if not 0 <= cell < size:
                raise ValueError(f"Cell {cell} is out of range")
            if not 0 <= clue <= len(grid.neighbors(cell)):
                raise ValueError(f"Clue {clue} is impossible at cell {cell}")
        if any(not 0 <= cell < size for cell in mines | safe):
            raise ValueError("Cell out of range")
        if mines & (safe | frozen.keys()):
            raise ContradictionError("A cell is both a mine and safe")
        if len(mines) > total_mines:
            raise ContradictionError("More proven mines than the mine total")
        unknown = frozenset(grid.cells()) - frozen.keys() - safe - mines
        self._assign(grid, total_mines, frozen, mines, safe, unknown, frozenset(frozen))

    def _assign(
        self,
        grid: Grid,
        total_mines: int,
        revealed: Mapping[int, int],
        mines: frozenset[int],
        safe: frozenset[int],
        unknown: frozenset[int],
        active: frozenset[int],
    ) -> None:
        # The only place fields are written.
        setter = object.__setattr__
        setter(self, "grid", grid)
        setter(self, "total_mines", total_mines)
        setter(self, "revealed", revealed)
        setter(self, "mines", mines)
        setter(self, "safe", safe)
        setter(self, "_unknown", unknown)
        setter(self, "_active", active)

    def __setattr__(self, name: str, value: Any) -> None:
        """Refuse assignment: states are immutable.

        Args:
            name: Attribute name.
            value: Ignored.

        Raises:
            AttributeError: Always.
        """
        raise AttributeError(f"KnowledgeState is immutable; cannot set {name!r}")

    def __delattr__(self, name: str) -> None:
        """Refuse deletion: states are immutable.

        Args:
            name: Attribute name.

        Raises:
            AttributeError: Always.
        """
        raise AttributeError(f"KnowledgeState is immutable; cannot delete {name!r}")

    def __repr__(self) -> str:
        """Summarize the state.

        Returns:
            Short description with counts.
        """
        return (
            f"KnowledgeState({self.grid.width}x{self.grid.height}, "
            f"opened={len(self.revealed)}, mines={len(self.mines)}, "
            f"safe={len(self.safe)}, unknown={len(self._unknown)})"
        )

    @property
    def known_safe(self) -> frozenset[int]:
        """Return every cell known to be safe, opened or not.

        Returns:
            Known safe cells.
        """
        return frozenset(self.revealed) | self.safe

    @property
    def unknown(self) -> frozenset[int]:
        """Return the cells whose status is not yet known.

        Returns:
            Unknown cells.
        """
        return self._unknown

    @property
    def remaining_mines(self) -> int:
        """Return the number of mines not yet proven.

        Returns:
            Mine total minus proven mines.
        """
        return self.total_mines - len(self.mines)

    @property
    def is_solved(self) -> bool:
        """Determine whether every cell's status is known.

        Returns:
            True when no unknown cell remains.
        """
        return len(self.revealed) + len(self.safe) + len(self.mines) == self.grid.size

    def _derive(
        self,
        revealed: Mapping[int, int],
        mines: frozenset[int],
        safe: frozenset[int],
        changed: frozenset[int],
        opened: frozenset[int] = frozenset(),
    ) -> KnowledgeState:
        # Build a state that differs from this one only in ``changed``
        # (cells that just became known; ``opened`` among them were
        # opened). Callers have validated the changed cells.
        if not isinstance(revealed, MappingProxyType):
            revealed = MappingProxyType(revealed)
        active = self._active | opened if opened else self._active
        new = KnowledgeState.__new__(KnowledgeState)
        new._assign(
            self.grid,
            self.total_mines,
            revealed,
            mines,
            safe,
            self._unknown - changed,
            active,
        )
        return new

    def narrowed(self, active: frozenset[int]) -> KnowledgeState:
        """Return this state with a smaller set of cells to scan.

        Args:
            active: The still-active opened cells, as returned by
                ``scan``; it must contain every opened cell that has an
                unknown neighbour.

        Returns:
            An equivalent state that ``clue_constraints`` scans faster.
        """
        new = KnowledgeState.__new__(KnowledgeState)
        new._assign(
            self.grid,
            self.total_mines,
            self.revealed,
            self.mines,
            self.safe,
            self._unknown,
            active,
        )
        return new

    def _check_cells(self, cells: Iterable[int]) -> None:
        size = self.grid.size
        if any(not 0 <= cell < size for cell in cells):
            raise ValueError("Cell out of range")

    def with_revealed(self, clues: Mapping[int, int]) -> KnowledgeState:
        """Open cells.

        Args:
            clues: Clue for each newly opened cell.

        Returns:
            Updated state; opened cells leave the unopened-safe set.

        Raises:
            ValueError: A cell or clue is invalid.
            ContradictionError: An opened cell is a proven mine.
        """
        self._check_cells(clues)
        for cell, clue in clues.items():
            if not 0 <= clue <= len(self.grid.neighbors(cell)):
                raise ValueError(f"Clue {clue} is impossible at cell {cell}")
        if self.mines.intersection(clues):
            raise ContradictionError("Opened a proven mine")
        opened = frozenset(clues)
        return self._derive(
            {**self.revealed, **clues}, self.mines, self.safe - opened, opened, opened
        )

    def with_mines(self, cells: Iterable[int]) -> KnowledgeState:
        """Mark cells as proven mines.

        Args:
            cells: Cells proven to be mines.

        Returns:
            Updated state.

        Raises:
            ValueError: A cell is out of range.
            ContradictionError: A cell is known safe, or the mine total
                is exceeded.
        """
        new = frozenset(cells)
        self._check_cells(new)
        if new & self.safe or any(cell in self.revealed for cell in new):
            raise ContradictionError("A cell is both a mine and safe")
        mines = self.mines | new
        if len(mines) > self.total_mines:
            raise ContradictionError("More proven mines than the mine total")
        return self._derive(self.revealed, mines, self.safe, new)

    def with_safe(self, cells: Iterable[int]) -> KnowledgeState:
        """Mark cells as proven safe without opening them.

        Args:
            cells: Cells proven safe.

        Returns:
            Updated state.

        Raises:
            ValueError: A cell is out of range.
            ContradictionError: A cell is a proven mine.
        """
        new = frozenset(cells) - self.revealed.keys()
        self._check_cells(new)
        if new & self.mines:
            raise ContradictionError("A cell is both a mine and safe")
        return self._derive(self.revealed, self.mines, self.safe | new, new)

    def frontier(self) -> frozenset[int]:
        """Return unknown cells adjacent to an opened cell.

        Returns:
            Frontier cells.
        """
        unknown = self._unknown
        return frozenset(
            n
            for cell in self.revealed
            for n in self.grid.neighbors(cell)
            if n in unknown
        )

    def clue_constraints(self) -> tuple[Constraint, ...]:
        """Build reduced constraints from opened clues.

        Each opened cell with unknown neighbours yields one constraint.
        Duplicate constraints are merged, keeping the lowest source cell.

        Returns:
            Constraints ordered by source cell.

        Raises:
            ContradictionError: A clue contradicts the known mines.
        """
        return self.scan()[0]

    def scan(self) -> tuple[tuple[Constraint, ...], frozenset[int]]:
        """Build the clue constraints and find the still-active cells.

        Returns:
            The constraints, as ``clue_constraints`` returns them, and
            the opened cells that still have an unknown neighbour (pass
            these to ``narrowed``).

        Raises:
            ContradictionError: A clue contradicts the known mines.
        """
        unknown = self._unknown
        mines = self.mines
        neighbors_of = self.grid.neighbors
        revealed = self.revealed
        seen: set[tuple[frozenset[int], int]] = set()
        result: list[Constraint] = []
        active: list[int] = []
        for cell in sorted(self._active):
            neighbors = neighbors_of(cell)
            cells = frozenset(n for n in neighbors if n in unknown)
            known = sum(1 for n in neighbors if n in mines)
            if not cells:
                if revealed[cell] != known:
                    raise ContradictionError(f"Clue at cell {cell} is violated")
                continue
            active.append(cell)
            constraint = Constraint(cells, revealed[cell] - known, Source.clue(cell))
            if constraint.key not in seen:
                seen.add(constraint.key)
                result.append(constraint)
        return tuple(result), frozenset(active)

    def global_constraint(self) -> Constraint:
        """Build the global mine-count constraint.

        Returns:
            Constraint over all unknown cells.

        Raises:
            ContradictionError: The remaining mines do not fit.
        """
        return Constraint(self._unknown, self.remaining_mines, Source.global_count())
