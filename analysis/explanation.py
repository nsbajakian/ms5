from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from analysis.proof_metrics import ProofMetrics


@dataclass(frozen=True, slots=True)
class ExplanationContext:
    """Provide optional analytical context for explanations."""

    metrics: ProofMetrics | None = None
    probability_summary: str | None = None

    @property
    def has_metrics(self) -> bool:
        """Determine whether proof metrics are available.

        Returns:
            True if metrics are present.
        """
        return self.metrics is not None

    @property
    def has_probability(self) -> bool:
        """Determine whether probability data is available.

        Returns:
            True if probability data is present.
        """
        return self.probability_summary is not None
