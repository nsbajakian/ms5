from __future__ import annotations

from generator.proof_state import ProofState
from generator.rules import ProofBuilder


def calculate_branching_factor(state: ProofState) -> float:
    """Compute proof branching factor.

    Args:
        state: Proof state.

    Returns:
        Number of available proof expansions.
    """
    return float(len(ProofBuilder(state).build().steps))
