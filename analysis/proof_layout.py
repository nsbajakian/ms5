from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from generator.proof import Proof


@dataclass(frozen=True, slots=True)
class RuleAggregation:
    """Aggregate proof-rule frequencies."""

    counts: dict[str, int]
    total_steps: int

    @classmethod
    def build(cls, proof: Proof) -> RuleAggregation:
        """Build rule-frequency information.

        Args:
            proof: Proof to analyze.

        Returns:
            Aggregated rule counts.
        """
        counts = Counter(step.rule for step in proof.steps)

        return cls(counts=dict(sorted(counts.items())), total_steps=proof.step_count)


@dataclass(frozen=True, slots=True)
class RuleSequenceSummary:
    """Preserve proof-rule ordering."""

    rules: tuple[str, ...]

    @classmethod
    def build(cls, proof: Proof) -> RuleSequenceSummary:
        """Build a rule sequence.

        Args:
            proof: Proof to summarize.

        Returns:
            Ordered rule sequence.
        """
        return cls(rules=tuple(step.rule for step in proof.steps))


@dataclass(frozen=True, slots=True)
class ExpansionTreeProjection:
    """Provide a read-only proof projection."""

    node_count: int
    rules: tuple[str, ...]

    @classmethod
    def build(cls, proof: Proof) -> ExpansionTreeProjection:
        """Build a deterministic proof projection.

        Args:
            proof: Proof to project.

        Returns:
            Read-only proof projection.
        """
        return cls(
            node_count=proof.step_count, rules=tuple(step.rule for step in proof.steps)
        )
