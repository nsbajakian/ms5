"""Independent proof checker: the trust anchor for published boards.

The checker shares no code with the rule engine or the enumeration
engine. It uses only ``Board``/``Grid``, the constraint data model and
the proof data types, and decides every step by plain search.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from board import Board, OpeningPolicy
from solver import Constraint, SourceKind
from solver.proof import Proof, ProofStep


class ProofError(ValueError):
    """Raised when a proof does not verify."""


class ProofChecker:
    """Replay a proof against a board and verify every step."""

    def check(self, board: Board, proof: Proof, policy: OpeningPolicy) -> None:
        """Verify a proof completely.

        Args:
            board: Board the proof claims to solve.
            proof: Proof to verify.
            policy: Opening policy the first click must satisfy.

        Raises:
            ProofError: Any check fails.
        """
        replay = _Replay(board)
        first = proof.first_click
        if not 0 <= first < board.grid.size or board.is_mine(first):
            raise ProofError("First click is not a safe cell")
        if policy is OpeningPolicy.OPENING and board.clue(first) != 0:
            raise ProofError("First click is not an opening")
        replay.open((first,))

        for index, step in enumerate(proof.steps):
            try:
                replay.apply(step)
            except ProofError as error:
                raise ProofError(f"Step {index}: {error}") from error

        if len(replay.revealed) + len(replay.mines) != board.grid.size:
            raise ProofError("Proof does not decide every cell")


class _Replay:
    def __init__(self, board: Board) -> None:
        self.board = board
        self.revealed: set[int] = set()
        self.mines: set[int] = set()

    def known(self, cell: int) -> bool:
        return cell in self.revealed or cell in self.mines

    def open(self, cells: Iterable[int]) -> set[int]:
        opened: set[int] = set()
        stack = list(cells)
        while stack:
            cell = stack.pop()
            if cell in self.revealed:
                continue
            self.revealed.add(cell)
            opened.add(cell)
            if self.board.clue(cell) == 0:
                stack.extend(self.board.grid.neighbors(cell))
        return opened

    def apply(self, step: ProofStep) -> None:
        if any(self.known(cell) for cell in step.conclusions):
            raise ProofError("Concludes an already-known cell")
        for premise in step.premises:
            self.check_premise(premise)
        check_implication(step.premises, step.safe, step.mines)
        self.mines |= step.mines
        opened = self.open(step.safe)
        if step.revealed and step.revealed != opened:
            raise ProofError("Recorded reveals do not match the board")

    def check_premise(self, premise: Constraint) -> None:
        grid = self.board.grid
        if premise.source.kind is SourceKind.GLOBAL:
            outside = set(grid.cells()) - premise.cells
            expected = self.board.mine_count - len(self.mines & outside)
        else:
            source = premise.source.cell
            if source not in self.revealed:
                raise ProofError(f"Premise source {source} is not open")
            neighbors = set(grid.neighbors(source))
            if not premise.cells <= neighbors:
                raise ProofError("Premise cells are not neighbours of its source")
            outside = neighbors - premise.cells
            expected = self.board.clue(source) - len(self.mines & outside)
        if not all(self.known(cell) for cell in outside):
            raise ProofError("Premise omits a cell that is not yet known")
        if premise.mines != expected:
            raise ProofError("Premise total does not match the board")


def check_implication(
    premises: Sequence[Constraint], safe: frozenset[int], mines: frozenset[int]
) -> None:
    """Verify that conclusions hold in every model of the premises.

    Args:
        premises: Constraints assumed true; at most one global.
        safe: Cells claimed safe.
        mines: Cells claimed to be mines.

    Raises:
        ProofError: The premises are inconsistent or a conclusion does
            not follow.
    """
    globals_ = [p for p in premises if p.source.kind is SourceKind.GLOBAL]
    local = [p for p in premises if p.source.kind is not SourceKind.GLOBAL]
    if len(globals_) > 1:
        raise ProofError("More than one global premise")
    total = globals_[0] if globals_ else None

    local_cells = frozenset().union(*(p.cells for p in local))
    free = (total.cells - local_cells) if total else frozenset()
    if not (safe | mines) <= local_cells | free:
        raise ProofError("Conclusion mentions a cell outside the premises")

    counted = total.cells if total else frozenset()
    components = [_Component(group, counted) for group in _components(local)]

    def feasible(frontier_mines: int) -> bool:
        if total is None:
            return True
        return total.mines - len(free) <= frontier_mines <= total.mines

    sums_all = _sums([c.totals() for c in components])
    if not any(feasible(s) for s in sums_all):
        raise ProofError("Premises are inconsistent")

    for index, component in enumerate(components):
        others = _sums([c.totals() for i, c in enumerate(components) if i != index])
        for cell in component.cells:
            for value, claimed in ((True, cell in safe), (False, cell in mines)):
                if claimed and any(
                    feasible(k + s)
                    for k in component.totals_with(cell, value)
                    for s in others
                ):
                    raise ProofError(f"Cell {cell} does not follow")

    if total is None:
        return
    reachable = [s for s in sums_all if feasible(s)]
    if free & safe and any(s < total.mines for s in reachable):
        raise ProofError("Off-frontier safety does not follow")
    if free & mines and any(total.mines - s < len(free) for s in reachable):
        raise ProofError("Off-frontier mines do not follow")


def _components(constraints: Sequence[Constraint]) -> list[list[Constraint]]:
    groups: list[tuple[set[int], list[Constraint]]] = []
    for constraint in constraints:
        cells = set(constraint.cells)
        members = [constraint]
        for group in [g for g in groups if g[0] & cells]:
            groups.remove(group)
            cells |= group[0]
            members.extend(group[1])
        groups.append((cells, members))
    return [members for _, members in groups]


def _sums(sets: Sequence[set[int]]) -> set[int]:
    result = {0}
    for options in sets:
        result = {a + b for a in result for b in options}
    return result


class _Component:
    def __init__(self, constraints: list[Constraint], counted: frozenset[int]) -> None:
        self.cells = sorted(frozenset().union(*(c.cells for c in constraints)))
        self.models: list[dict[int, bool]] = []
        self._search(constraints, {}, 0)
        self.counted = counted

    def _search(
        self, constraints: list[Constraint], assignment: dict[int, bool], index: int
    ) -> None:
        for c in constraints:
            mines = sum(1 for cell in c.cells if assignment.get(cell) is True)
            open_ = sum(1 for cell in c.cells if cell not in assignment)
            if mines > c.mines or mines + open_ < c.mines:
                return
        if index == len(self.cells):
            self.models.append(dict(assignment))
            return
        cell = self.cells[index]
        for value in (False, True):
            assignment[cell] = value
            self._search(constraints, assignment, index + 1)
            del assignment[cell]

    def _count(self, model: dict[int, bool]) -> int:
        return sum(1 for cell, value in model.items() if value and cell in self.counted)

    def totals(self) -> set[int]:
        return {self._count(m) for m in self.models}

    def totals_with(self, cell: int, value: bool) -> set[int]:
        return {self._count(m) for m in self.models if m[cell] is value}
