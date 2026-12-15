from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from generator.explanation import ExplanationStep, ProofExplanation


class ExplanationFormatter:
    """Render explanation objects into human-readable text."""

    def format_step(self, step: ExplanationStep) -> str:
        """Render a single explanation step.

        Args:
            step: Explanation step to render.

        Returns:
            Human-readable explanation text.
        """
        outputs = ", ".join(str(value) for value in sorted(step.derived_outputs))

        return f"Rule: {step.rule}\n{step.explanation_text}\nOutputs: [{outputs}]"

    def format_proof(self, explanation: ProofExplanation) -> str:
        """Render an entire proof explanation.

        Args:
            explanation: Explanation sequence.

        Returns:
            Deterministically formatted proof explanation.
        """
        rendered_steps: list[str] = []

        for index, step in enumerate(explanation.steps, start=1):
            rendered_steps.append(f"Step {index}\n{self.format_step(step)}")

        return "\n\n".join(rendered_steps)
