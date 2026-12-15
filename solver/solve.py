from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .constraint import Constraint, ContradictionError
from .knowledge import KnowledgeState
from .oracle import Oracle
from .proof import ProofStep, Tier
from .rules import pair_steps, trivial_steps


class SolveStatus(StrEnum):
    """Report how solving ended."""

    SOLVED = "solved"
    STUCK = "stuck"


@dataclass(frozen=True, slots=True)
class SolveResult:
    """Outcome of propagating deductions to a fixpoint.

    ``available`` holds, for each round, how many deductions the
    winning tier offered.
    """

    status: SolveStatus
    steps: tuple[ProofStep, ...]
    state: KnowledgeState
    available: tuple[int, ...]

    @property
    def solved(self) -> bool:
        """Determine whether every cell was decided.

        Returns:
            True when solved.
        """
        return self.status is SolveStatus.SOLVED


class Solver:
    """Propagate deductions, lowest tier first, until nothing changes."""

    def __init__(self, max_tier: Tier = Tier.T1) -> None:
        """Initialize the solver.

        Args:
            max_tier: Highest tier the solver may use.
        """
        self._max_tier = max_tier

    @property
    def max_tier(self) -> Tier:
        """Return the highest tier the solver may use.

        Returns:
            Tier ceiling.
        """
        return self._max_tier

    def next_steps(self, state: KnowledgeState) -> list[ProofStep]:
        """Find deductions at the lowest tier that yields any.

        Args:
            state: Current knowledge.

        Returns:
            Steps from one tier, or an empty list when stuck.
        """
        constraints = state.clue_constraints()
        for tier in Tier:
            if tier > self._max_tier:
                break
            steps = self._tier_steps(tier, constraints)
            if steps:
                return steps
        return []

    def _tier_steps(
        self, tier: Tier, constraints: tuple[Constraint, ...]
    ) -> list[ProofStep]:
        if tier is Tier.T0:
            return trivial_steps(constraints)
        if tier is Tier.T1:
            return pair_steps(constraints)
        return []

    def solve(self, state: KnowledgeState, oracle: Oracle | None = None) -> SolveResult:
        """Propagate to a fixpoint.

        With an oracle, proven-safe cells are opened (with cascades) and
        their clues join the reasoning. Without one, they are only
        marked safe.

        Args:
            state: Starting knowledge.
            oracle: Optional board oracle.

        Returns:
            Solve result with the recorded proof steps.

        Raises:
            ContradictionError: The known facts are inconsistent.
        """
        steps: list[ProofStep] = []
        available: list[int] = []
        while not state.is_solved:
            round_steps = self.next_steps(state)
            if not round_steps:
                break
            available.append(len(round_steps))
            for step in round_steps:
                state, applied = _apply(state, step, oracle)
                if applied is not None:
                    steps.append(applied)
        status = SolveStatus.SOLVED if state.is_solved else SolveStatus.STUCK
        return SolveResult(status, tuple(steps), state, tuple(available))


def _apply(
    state: KnowledgeState, step: ProofStep, oracle: Oracle | None
) -> tuple[KnowledgeState, ProofStep | None]:
    if step.safe & state.mines or step.mines & state.known_safe:
        raise ContradictionError("Deductions disagree about a cell")
    unknown = state.unknown
    safe = step.safe & unknown
    mines = step.mines & unknown
    if not safe and not mines:
        return state, None
    state = state.with_mines(mines)
    revealed: frozenset[int] = frozenset()
    if oracle is None:
        state = state.with_safe(safe)
    else:
        before = state.revealed.keys()
        after = oracle.reveal(state, sorted(safe))
        revealed = frozenset(after.revealed.keys() - before)
        state = after
    return state, ProofStep(step.rule, step.premises, safe, mines, revealed)
