from __future__ import annotations

from collections.abc import Iterable

from board import Board

from .knowledge import KnowledgeState


class MineRevealedError(RuntimeError):
    """Raised when a reveal hits a mine, which indicates a solver bug."""


class Oracle:
    """Answer reveal requests against a known board."""

    def __init__(self, board: Board) -> None:
        """Initialize the oracle.

        Args:
            board: Board to reveal from.
        """
        self._board = board

    @property
    def board(self) -> Board:
        """Return the underlying board.

        Returns:
            Board.
        """
        return self._board

    def start(self, first_click: int) -> KnowledgeState:
        """Build the state after the first click.

        Args:
            first_click: Clicked cell id.

        Returns:
            State with the first click (and any cascade) opened.
        """
        empty = KnowledgeState(self._board.grid, self._board.mine_count)
        return self.reveal(empty, (first_click,))

    def reveal(self, state: KnowledgeState, cells: Iterable[int]) -> KnowledgeState:
        """Open cells, cascading through zeros.

        Args:
            state: Current state.
            cells: Cells to open.

        Returns:
            Updated state.

        Raises:
            MineRevealedError: A requested cell holds a mine.
        """
        board = self._board
        opened: dict[int, int] = {}
        stack = list(cells)
        while stack:
            cell = stack.pop()
            if cell in opened or cell in state.revealed:
                continue
            if board.is_mine(cell):
                raise MineRevealedError(f"Cell {cell} is a mine")
            clue = board.clue(cell)
            opened[cell] = clue
            if clue == 0:
                stack.extend(board.grid.neighbors(cell))
        return state.with_revealed(opened)
