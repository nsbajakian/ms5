from __future__ import annotations

from generator.proof import Proof
from generator.proof_step import ProofStep

from .explanation_step import ExplanationStep
from .proof_explanation import ProofExplanation


class UnsupportedExplanationRuleError(ValueError):
    """Raised when no explanation template exists for a rule."""


class ExplanationBuilder:
    """Create human-readable explanations from proof steps."""

    def build_step(self, step: ProofStep) -> ExplanationStep:
        """Build an explanation step.

        Args:
            step: Proof step to explain.

        Returns:
            Generated explanation step.

        Raises:
            UnsupportedExplanationRuleError:
                Rule is not supported.
        """
        text = self._build_text(step)

        return ExplanationStep(
            proof_step=step,
            rule=step.rule,
            explanation_text=text,
            supporting_inputs=step.inputs,
            derived_outputs=step.outputs,
        )

    def _build_text(self, step: ProofStep) -> str:
        outputs = ", ".join(str(value) for value in sorted(step.outputs))

        if step.rule == "Zero":
            return (
                f"Constraint cells [{outputs}] contain zero mines. "
                f"Therefore cells [{outputs}] are safe."
            )

        if step.rule == "Full":
            return (
                f"Constraint cells [{outputs}] are all mines. "
                f"Therefore cells [{outputs}] are mines."
            )

        if step.rule == "SubsetSafe":
            return f"Subset deduction identified cells [{outputs}] as safe."

        if step.rule == "SubsetMine":
            return f"Subset deduction identified cells [{outputs}] as mines."

        if step.rule == "OverlapSafe":
            return f"Overlap deduction identified cells [{outputs}] as safe."

        if step.rule == "OverlapMine":
            return f"Overlap deduction identified cells [{outputs}] as mines."

        raise UnsupportedExplanationRuleError(f"Unsupported rule: {step.rule}")

    def build_proof(self, proof: Proof) -> ProofExplanation:
        """Convert a proof into an explanation sequence.

        Args:
            proof: Proof to convert.

        Returns:
            Converted proof explanation.
        """
        return ProofExplanation(
            steps=tuple(self.build_step(step) for step in proof.steps)
        )
