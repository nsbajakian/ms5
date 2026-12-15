from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from board import Grid

from .constraint import Constraint, ContradictionError, Source


@dataclass(frozen=True, slots=True, eq=False)
class KnowledgeState:
    """Capture what is known about a board at one moment.

    ``revealed`` maps each opened cell to its clue. ``mines`` holds
    proven mines and ``safe`` holds cells proven safe but not opened.
    Instances are immutable; updates return new instances.
    """

    grid: Grid
    total_mines: int
    revealed: Mapping[int, int] = field(default_factory=dict)
    mines: frozenset[int] = frozenset()
    safe: frozenset[int] = frozenset()
    # Caches. ``_active`` holds opened cells that may still have unknown
    # neighbours (None means "all opened cells"); a settled cell never
    # becomes active again, so derived states inherit the narrowed set.
    _unknown: frozenset[int] | None = field(default=None, init=False, repr=False)
    _active: frozenset[int] | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        """Validate and freeze the state.

        Raises:
            ValueError: A cell is out of range, a clue is invalid, or
                the mine total does not fit the grid.
            ContradictionError: A cell is both a mine and safe.
        """
        object.__setattr__(self, "revealed", MappingProxyType(dict(self.revealed)))
        size = self.grid.size
        if not 0 <= self.total_mines <= size:
            raise ValueError("Mine total does not fit the grid")
        for cell, clue in self.revealed.items():
            if not 0 <= cell < size:
                raise ValueError(f"Cell {cell} is out of range")
            if not 0 <= clue <= len(self.grid.neighbors(cell)):
                raise ValueError(f"Clue {clue} is impossible at cell {cell}")
        if any(not 0 <= cell < size for cell in self.mines | self.safe):
            raise ValueError("Cell out of range")
        if self.mines & (self.safe | self.revealed.keys()):
            raise ContradictionError("A cell is both a mine and safe")
        if len(self.mines) > self.total_mines:
            raise ContradictionError("More proven mines than the mine total")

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
        if self._unknown is None:
            unknown = frozenset(self.grid.cells()) - self.known_safe - self.mines
            object.__setattr__(self, "_unknown", unknown)
            return unknown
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
        opened: Iterable[int] = (),
    ) -> KnowledgeState:
        # Updates validate only the changed cells, then skip __post_init__.
        # ``changed`` lists cells that just became known.
        new = object.__new__(KnowledgeState)
        object.__setattr__(new, "grid", self.grid)
        object.__setattr__(new, "total_mines", self.total_mines)
        if not isinstance(revealed, MappingProxyType):
            revealed = MappingProxyType(revealed)
        object.__setattr__(new, "revealed", revealed)
        object.__setattr__(new, "mines", mines)
        object.__setattr__(new, "safe", safe)
        object.__setattr__(new, "_unknown", self.unknown - changed)
        active = None if self._active is None else self._active.union(opened)
        object.__setattr__(new, "_active", active)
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
            {**self.revealed, **clues},
            self.mines,
            self.safe - opened,
            opened,
            opened,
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
        unknown = self.unknown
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
        unknown = self.unknown
        mines = self.mines
        candidates = self.revealed.keys() if self._active is None else self._active
        seen: set[tuple[frozenset[int], int]] = set()
        result: list[Constraint] = []
        active: list[int] = []
        for cell in sorted(candidates):
            neighbors = self.grid.neighbors(cell)
            cells = frozenset(n for n in neighbors if n in unknown)
            known = sum(1 for n in neighbors if n in mines)
            if not cells:
                if self.revealed[cell] != known:
                    raise ContradictionError(f"Clue at cell {cell} is violated")
                continue
            active.append(cell)
            constraint = Constraint(
                cells, self.revealed[cell] - known, Source.clue(cell)
            )
            if constraint.key not in seen:
                seen.add(constraint.key)
                result.append(constraint)
        object.__setattr__(self, "_active", frozenset(active))
        return tuple(result)

    def global_constraint(self) -> Constraint:
        """Build the global mine-count constraint.

        Returns:
            Constraint over all unknown cells.

        Raises:
            ContradictionError: The remaining mines do not fit.
        """
        return Constraint(self.unknown, self.remaining_mines, Source.global_count())
