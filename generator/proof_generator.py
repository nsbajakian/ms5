from __future__ import annotations

from generator.rules import ProofBuilder

from .proof import Proof
from .proof_state import ProofState


def generate_zero_full_proof(state: ProofState) -> tuple[Proof, ProofState]:
    """Generate and replay a proof.

    Args:
        state: Initial proof state.

    Returns:
        Generated proof and resulting proof state.
    """
    builder = ProofBuilder(state)

    proof = builder.build()

    current = state

    for step in proof.steps:
        current = builder.apply_step(current, step)

    return proof, current
