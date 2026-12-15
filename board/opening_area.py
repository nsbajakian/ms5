from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class OpeningPolicy(StrEnum):
    """Define opening-area protection policies."""

    CLICK_ONLY = "click_only"
    SAFE_3X3 = "safe_3x3"


@dataclass(frozen=True, slots=True)
class OpeningArea:
    """Represent protected opening cells."""

    protected_cells: frozenset[int]

    @classmethod
    def build(
        cls, width: int, height: int, clicked_cell: int, policy: OpeningPolicy
    ) -> OpeningArea:
        """Build an opening area.

        Args:
            width: Board width.
            height: Board height.
            clicked_cell: Clicked cell index.
            policy: Opening protection policy.

        Returns:
            Constructed opening area.
        """
        x = clicked_cell % width
        y = clicked_cell // width

        protected: set[int] = {clicked_cell}

        if policy is OpeningPolicy.SAFE_3X3:
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nx = x + dx
                    ny = y + dy

                    if 0 <= nx < width and 0 <= ny < height:
                        protected.add(ny * width + nx)

        return cls(frozenset(protected))
