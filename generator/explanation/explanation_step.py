from __future__ import annotations

from dataclasses import dataclass

from generator.proof_step import ProofStep


@dataclass(frozen=True, slots=True)
class ExplanationStep:
    """Represent a human-readable explanation of a proof step."""

    proof_step: ProofStep
    rule: str
    explanation_text: str
    supporting_inputs: tuple[int, ...]
    derived_outputs: tuple[int, ...]
