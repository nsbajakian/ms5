from __future__ import annotations

from analysis import analyze_proof
from generator.proof import Proof
from generator.proof_state import ProofState
from generator.proof_step import ProofStep
from generator.realization import ProofRealizer, UnrealizableProofError
from generator.rules import ProofBuilder

from .branching_factor import calculate_branching_factor
from .proof_expansion_strategy import ProofExpansionStrategy
from .proof_objectives import ProofObjectives


class DifficultyTargetNotReached(RuntimeError):
    """Raised when expansion cannot reach objectives."""


class UnrealizableExpansionError(RuntimeError):
    """Raised when an expansion creates an unrealizable state."""


class ProofExpander:
    """Actively grow proofs toward objectives."""

    def __init__(self, state: ProofState, objectives: ProofObjectives) -> None:
        """Initialize the proof expander.

        Args:
            state: Starting proof state.
            objectives: Active expansion objectives.
        """
        self._state = state
        self._objectives = objectives
        self._strategy = ProofExpansionStrategy()

    def _is_realizable(self, state: ProofState) -> bool:
        """Determine whether a proof state remains realizable.

        Args:
            state: State to validate.

        Returns:
            True if at least one satisfying realization exists.
        """
        try:
            return ProofRealizer(state.constraints).model_count() > 0
        except UnrealizableProofError:
            return False

    def build(self) -> tuple[Proof, ProofState]:
        """Expand a proof until objectives are satisfied.

        Returns:
            Generated proof and final proof state.

        Raises:
            DifficultyTargetNotReached:
                Objectives could not be achieved.
        """
        proof = Proof()
        state = self._state

        while True:
            metrics = analyze_proof(proof, state)

            metrics = metrics.__class__(
                proof_depth=metrics.proof_depth,
                deduction_count=metrics.deduction_count,
                frontier_size=metrics.frontier_size,
                overlap_steps=metrics.overlap_steps,
                branching_factor=calculate_branching_factor(state),
            )

            if self._objectives.satisfied_by(metrics):
                return proof, state

            existing = set(proof.steps)

            candidates = [
                candidate
                for candidate in ProofBuilder(state).build().steps
                if candidate not in existing
            ]

            if not candidates:
                raise DifficultyTargetNotReached("No remaining proof-growth actions")

            valid_candidates: list[ProofStep] = []

            for candidate in candidates:
                projected_state = ProofBuilder.apply_step(state, candidate)

                if self._is_realizable(projected_state):
                    valid_candidates.append(candidate)

            if not valid_candidates:
                raise DifficultyTargetNotReached("No realizable expansion candidate")

            step = self._strategy.choose_best(
                proof, state, self._objectives, valid_candidates
            )

            if step is None:
                raise DifficultyTargetNotReached("No valid expansion candidate")

            next_state = ProofBuilder.apply_step(state, step)

            if not self._is_realizable(next_state):
                raise UnrealizableExpansionError("Selected expansion is not realizable")

            proof.add_step(step)
            state = next_state

    def candidate_count(self, state: ProofState) -> int:
        """Count realizable proof expansions.

        Args:
            state: State to evaluate.

        Returns:
            Number of realizable proof-expansion candidates.
        """
        return sum(
            1
            for candidate in ProofBuilder(state).build().steps
            if self._is_realizable(ProofBuilder.apply_step(state, candidate))
        )
