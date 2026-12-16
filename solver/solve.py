from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .constraint import Constraint, ContradictionError
from .enumeration import RegionCache
from .knowledge import KnowledgeState
from .oracle import Oracle
from .proof import ProofStep, Tier
from .rules import global_steps, pair_steps, region_steps, trivial_steps


class SolveStatus(StrEnum):
    """Report how solving ended."""

    SOLVED = "solved"
    STUCK = "stuck"


@dataclass(frozen=True, slots=True)
class SolveResult:
    """Outcome of propagating deductions to a fixpoint.

    ``available`` holds, for each round, how many deductions the
    winning tier offered. ``rounds`` holds, for each round, the state it
    started from and how many steps preceded it; ``resume`` uses these
    to replay an unchanged prefix.
    """

    status: SolveStatus
    steps: tuple[ProofStep, ...]
    state: KnowledgeState
    available: tuple[int, ...]
    rounds: tuple[tuple[KnowledgeState, int], ...] = ()

    @property
    def solved(self) -> bool:
        """Determine whether every cell was decided.

        Returns:
            True when solved.
        """
        return self.status is SolveStatus.SOLVED


class Solver:
    """Propagate deductions, lowest tier first, until nothing changes."""

    def __init__(
        self,
        max_tier: Tier = Tier.T3,
        region_cap: int = 40,
        cache: RegionCache | None = None,
    ) -> None:
        """Initialize the solver.

        Args:
            max_tier: Highest tier the solver may use.
            region_cap: Largest region (in cells) T2/T3 will enumerate.
            cache: Region-table cache; a private one is made if omitted.
        """
        self._max_tier = max_tier
        self._region_cap = region_cap
        self._cache = cache if cache is not None else RegionCache()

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
        return self._round(state)[0]

    def _round(self, state: KnowledgeState) -> tuple[list[ProofStep], KnowledgeState]:
        # One scan of the clues per round; the narrowed state skips cells
        # that have settled, so later rounds scan less.
        constraints, active = state.scan()
        state = state.narrowed(active)
        for tier in Tier:
            if tier > self._max_tier:
                break
            steps = self._tier_steps(tier, state, constraints)
            if steps:
                return steps, state
        return [], state

    @property
    def cache(self) -> RegionCache:
        """Return the region-table cache.

        Returns:
            Cache shared by T2 and T3.
        """
        return self._cache

    def _tier_steps(
        self, tier: Tier, state: KnowledgeState, constraints: tuple[Constraint, ...]
    ) -> list[ProofStep]:
        if tier is Tier.T0:
            return trivial_steps(constraints)
        if tier is Tier.T1:
            return pair_steps(constraints)
        if tier is Tier.T2:
            return region_steps(constraints, self._cache, self._region_cap)
        return global_steps(state, constraints, self._cache, self._region_cap)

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
        return self._run(state, oracle, [], [], [])

    def resume(
        self, previous: SolveResult, round_index: int, oracle: Oracle | None
    ) -> SolveResult:
        """Re-solve from the start of an earlier round.

        Rounds before ``round_index`` are kept as they are. The caller
        must ensure that those rounds' starting states are still accurate
        for ``oracle``; the result is then identical to a fresh solve.

        Args:
            previous: Earlier result to resume from.
            round_index: First round to recompute.
            oracle: Optional board oracle.

        Returns:
            Solve result.
        """
        state, step_count = previous.rounds[round_index]
        return self._run(
            state,
            oracle,
            list(previous.steps[:step_count]),
            list(previous.available[:round_index]),
            list(previous.rounds[:round_index]),
        )

    def _run(
        self,
        state: KnowledgeState,
        oracle: Oracle | None,
        steps: list[ProofStep],
        available: list[int],
        rounds: list[tuple[KnowledgeState, int]],
    ) -> SolveResult:
        while not state.is_solved:
            round_steps, state = self._round(state)
            if not round_steps:
                break
            rounds.append((state, len(steps)))
            available.append(len(round_steps))
            for step in round_steps:
                state, applied = _apply(state, step, oracle)
                if applied is not None:
                    steps.append(applied)
        status = SolveStatus.SOLVED if state.is_solved else SolveStatus.STUCK
        return SolveResult(status, tuple(steps), state, tuple(available), tuple(rounds))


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
    if mines:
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
