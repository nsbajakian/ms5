from __future__ import annotations

from dataclasses import dataclass, field

from .proof_step import ProofStep


@dataclass(slots=True)
class Proof:
    """Maintain an ordered collection of proof steps."""

    steps: list[ProofStep] = field(default_factory=list)

    def add_step(self, step: ProofStep) -> None:
        """Append a proof step.

        Args:
            step: Step to append.
        """
        self.steps.append(step)

    @property
    def step_count(self) -> int:
        """Return the number of proof steps.

        Returns:
            Total proof-step count.
        """
        return len(self.steps)
