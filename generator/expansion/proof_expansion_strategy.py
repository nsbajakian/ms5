from __future__ import annotations

from dataclasses import dataclass

from analysis import analyze_proof
from generator.proof import Proof
from generator.proof_state import ProofState
from generator.proof_step import ProofStep

from .proof_objectives import ProofObjectives


@dataclass(frozen=True, slots=True)
class ExpansionCandidate:
    """Represent a possible proof-growth action."""

    step: ProofStep
    score: int


class ProofExpansionStrategy:
    """Select proof-expansion candidates."""

    def choose_best(
        self,
        proof: Proof,
        state: ProofState,
        objectives: ProofObjectives,
        candidates: list[ProofStep],
    ) -> ProofStep | None:
        """Choose the best candidate.

        Args:
            proof: Current proof.
            state: Current proof state.
            objectives: Active objectives.
            candidates: Candidate steps.

        Returns:
            Best candidate or None.
        """
        best: ExpansionCandidate | None = None

        current_metrics = analyze_proof(proof, state)

        for step in candidates:
            projected_depth = current_metrics.proof_depth + 1
            projected_deductions = current_metrics.deduction_count + len(step.outputs)

            score = 0

            if projected_depth < objectives.min_depth:
                score += 5

            if projected_deductions < objectives.min_deductions:
                score += len(step.outputs)

            if step.rule.startswith("Overlap"):
                score += 3

            candidate = ExpansionCandidate(step=step, score=score)

            if best is None or candidate.score > best.score:
                best = candidate

        return None if best is None else best.step
