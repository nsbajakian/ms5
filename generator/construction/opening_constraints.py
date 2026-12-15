from __future__ import annotations

from board import OpeningArea
from generator.proof_state import ProofState


def build_opening_constraints(state: ProofState, opening: OpeningArea) -> ProofState:
    """Inject protected opening cells into a proof state.

    Args:
        state: Proof state.
        opening: Opening area.

    Returns:
        Updated proof state.
    """
    updated = state

    for variable_id in opening.protected_cells:
        updated = updated.add_safe(variable_id)

    return updated
