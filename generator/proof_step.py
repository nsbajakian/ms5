from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ProofStep:
    """Represent a single deduction within a proof."""

    rule: str
    inputs: tuple[int, ...]
    outputs: tuple[int, ...]

    @property
    def output_count(self) -> int:
        """Return the number of outputs.

        Returns:
            Number of derived variables.
        """
        return len(self.outputs)
