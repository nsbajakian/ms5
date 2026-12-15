from __future__ import annotations

from .proof_explanation import ProofExplanation


class ExplanationValidationError(RuntimeError):
    """Raised when an explanation is inconsistent with its proof."""


def validate_explanation(explanation: ProofExplanation) -> None:
    """Validate explanation consistency.

    Args:
        explanation: Explanation sequence to validate.

    Raises:
        ExplanationValidationError:
            Explanation is inconsistent with its originating proof.
    """
    for step in explanation.steps:
        if step.proof_step is None:
            raise ExplanationValidationError(
                "Explanation step does not reference a proof step"
            )

        if step.rule != step.proof_step.rule:
            raise ExplanationValidationError(
                "Explanation rule does not match originating proof step"
            )

        if step.derived_outputs != step.proof_step.outputs:
            raise ExplanationValidationError(
                "Explanation outputs do not match proof outputs"
            )

        if not step.explanation_text.strip():
            raise ExplanationValidationError("Explanation text is empty")
