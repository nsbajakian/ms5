from __future__ import annotations

from dataclasses import dataclass

from .explanation_step import ExplanationStep


@dataclass(frozen=True, slots=True)
class ProofExplanation:
    """Store an ordered explanation sequence for a proof."""

    steps: tuple[ExplanationStep, ...]

    @property
    def step_count(self) -> int:
        """Return the number of explanation steps.

        Returns:
            Total explanation-step count.
        """
        return len(self.steps)
