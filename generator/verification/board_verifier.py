from __future__ import annotations

from generator.proof_state import ProofState
from generator.rules import ProofBuilder


class UnsolvableBoardError(RuntimeError):
    """Raised when a proof state does not fully resolve the board."""

    pass


def verify_complete_solution(initial_state: ProofState) -> None:
    """Verify that a proof completely solves a state.

    Args:
        initial_state: Initial proof state to validate.

    Raises:
        UnsolvableBoardError: One or more cells remain unresolved
            after replaying the proof.
    """
    proof = ProofBuilder(initial_state).build()

    state = initial_state

    for step in proof.steps:
        state = ProofBuilder.apply_step(state, step)

    unresolved = state.unresolved - state.forced_safe - state.forced_mines

    if unresolved:
        raise UnsolvableBoardError(f"{len(unresolved)} cells remain unresolved")


def verify_opening_area(
    assignment: dict[int, bool], protected_cells: frozenset[int]
) -> None:
    """Verify opening-area safety.

    Args:
        assignment: Mine assignment.
        protected_cells: Protected cells.

    Raises:
        UnsolvableBoardError: Protected cell contains a mine.
    """
    for cell in protected_cells:
        if assignment.get(cell, False):
            raise UnsolvableBoardError("Protected opening contains a mine")
