from __future__ import annotations

from generator.proof import Proof
from generator.proof_state import ProofState
from generator.proof_step import ProofStep

from .proof_templates import full_rule, overlap_rule, subset_rule, zero_rule


class ProofBuilder:
    """Construct deductions from a proof state."""

    def __init__(self, state: ProofState) -> None:
        """Initialize the builder.

        Args:
            state: Initial proof state.
        """

        self._state = state

    def build(self) -> Proof:
        """Generate a proof from the current state.

        Returns:
            Generated proof.
        """
        proof = Proof()

        constraints = self._state.constraints.constraints

        #
        # Zero / Full
        #

        for constraint in constraints:
            step = zero_rule(constraint)

            if step is not None:
                proof.add_step(step)
                continue

            step = full_rule(constraint)

            if step is not None:
                proof.add_step(step)

        #
        # Subset
        #

        for smaller in constraints:
            for larger in constraints:
                if smaller is larger:
                    continue

                step = subset_rule(smaller, larger)

                if step is not None:
                    proof.add_step(step)

        #
        # Overlap
        #
        for left in constraints:
            for right in constraints:
                if left is right:
                    continue

                for step in overlap_rule(left, right):
                    proof.add_step(step)

        return proof

    @staticmethod
    def apply_step(state: ProofState, step: ProofStep) -> ProofState:
        """Apply a proof step to a state.

        Args:
            state: State to update.
            step: Proof step to apply.

        Returns:
            Updated proof state.
        """
        result = state

        if step.rule in {"Zero", "SubsetSafe", "OverlapSafe"}:
            for variable_id in step.outputs:
                result = result.add_safe(variable_id)

        elif step.rule in {"Full", "SubsetMine", "OverlapMine"}:
            for variable_id in step.outputs:
                result = result.add_mine(variable_id)

        return result
