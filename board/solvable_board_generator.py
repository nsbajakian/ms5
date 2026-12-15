from __future__ import annotations

from board import Board
from board.opening_area import OpeningArea, OpeningPolicy
from generator.construction import assignment_to_board, build_opening_constraints
from generator.expansion import ProofExpander, ProofObjectives
from generator.proof_state import ProofState
from generator.realization import GlobalMineRealizer
from generator.verification import verify_complete_solution, verify_opening_area


class SolvableBoardGenerator:
    """Generate a fully solvable board from a proof state."""

    def __init__(
        self,
        state: ProofState,
        width: int,
        height: int,
        mine_count: int,
        opening_policy: OpeningPolicy | None = None,
        clicked_cell: int | None = None,
        difficulty: ProofObjectives | None = None,
    ) -> None:
        """Initialize the board generator.

        Args:
            state: Proof state to realize.
            width: Board width.
            height: Board height.
            mine_count: Exact mine count.
            opening_policy: Optional opening policy.
            clicked_cell: Optional protected click cell.
        """

        self._state = state
        self._width = width
        self._height = height
        self._mine_count = mine_count
        self._opening_policy = opening_policy
        self._clicked_cell = clicked_cell
        self._difficulty = difficulty

    def generate(self) -> Board:
        """Generate a board satisfying the proof constraints.

        Returns:
            Generated solvable board.
        """
        state = self._state

        if self._difficulty is not None:
            _, state = ProofExpander(state, self._difficulty).build()

        if self._opening_policy is None or self._clicked_cell is None:
            verify_complete_solution(state)

            assignment = GlobalMineRealizer(
                state.constraints, self._mine_count
            ).realize()

            return assignment_to_board(assignment, self._width, self._height)

        opening = OpeningArea.build(
            self._width, self._height, self._clicked_cell, self._opening_policy
        )

        state = build_opening_constraints(state, opening)

        verify_complete_solution(state)

        assignment = GlobalMineRealizer(
            state.constraints, self._mine_count, protected_cells=opening.protected_cells
        ).realize()

        verify_opening_area(assignment, opening.protected_cells)

        return assignment_to_board(assignment, self._width, self._height)
