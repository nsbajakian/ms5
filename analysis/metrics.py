"""Proof dependency graphs and the single definition of every metric."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from board import Grid
from solver import Proof, Rule, SourceKind, Tier

from .proof_graph import ProofEdge, ProofGraph, ProofNode
from .proof_graph_metrics import ProofGraphAnalyzer

# Difficulty score, calibrated in R8 on 200 seeds per level (see
# docs/benchmarks.md). The required tier sets a band of TIER_BAND points;
# within the band, a raw count of hard steps and proof depth is squashed
# into [0, TIER_BAND) so it can never cross into the next band:
#   raw   = sum(TIER_WEIGHTS[t] * steps_t) + OVERLAP_WEIGHT * overlaps
#           + DEPTH_WEIGHT * depth
#   score = TIER_BAND * max_tier + TIER_BAND * raw / (raw + SATURATION)
TIER_WEIGHTS: Mapping[Tier, float] = MappingProxyType(
    {Tier.T0: 0.0, Tier.T1: 1.0, Tier.T2: 5.0, Tier.T3: 10.0}
)
OVERLAP_WEIGHT = 1.0
DEPTH_WEIGHT = 0.25
TIER_BAND = 100.0
SATURATION = 50.0


def build_proof_graph(proof: Proof, grid: Grid) -> ProofGraph:
    """Build the dependency graph of a proof.

    Step ``j`` depends on step ``i`` when ``i`` decided or opened a cell
    that ``j`` relies on: the opened cell behind one of ``j``'s clues, or
    a cell removed from that clue's constraint because it was known.

    Args:
        proof: Proof.
        grid: Board geometry.

    Returns:
        Graph with one node per step and immediate-provenance edges.
    """
    nodes = tuple(
        ProofNode(
            node_id=index,
            proof_step_index=index,
            rule=step.rule.value,
            inputs=tuple(sorted(step.premise_cells)),
            outputs=tuple(sorted(step.conclusions)),
        )
        for index, step in enumerate(proof.steps)
    )
    produced_by: dict[int, int] = {}
    edges: list[ProofEdge] = []
    for target, step in enumerate(proof.steps):
        used: set[int] = set()
        for premise in step.premises:
            if premise.source.kind is SourceKind.CLUE:
                source = premise.source.cell
                used.add(source)
                used.update(set(grid.neighbors(source)) - premise.cells)
        by_source: dict[int, set[int]] = {}
        for cell in used:
            origin = produced_by.get(cell)
            if origin is not None:
                by_source.setdefault(origin, set()).add(cell)
        edges.extend(
            ProofEdge(origin, target, tuple(sorted(cells)))
            for origin, cells in sorted(by_source.items())
        )
        for cell in step.conclusions | step.revealed:
            produced_by[cell] = target
    return ProofGraph(nodes=nodes, edges=tuple(edges))


@dataclass(frozen=True, slots=True)
class ProofMetrics:
    """Complexity metrics of one proof."""

    steps_by_tier: Mapping[Tier, int]
    steps_by_rule: Mapping[Rule, int]
    max_tier: Tier | None
    deduction_count: int
    proof_depth: int
    mean_available_deductions: float

    @property
    def raw_score(self) -> float:
        """Return the within-tier difficulty before squashing.

        Returns:
            Weighted tier steps, plus weighted Overlap steps (harder than
            Subset) and weighted proof depth.
        """
        weighted = sum(TIER_WEIGHTS[t] * n for t, n in self.steps_by_tier.items())
        overlaps = OVERLAP_WEIGHT * self.steps_by_rule.get(Rule.OVERLAP, 0)
        return weighted + overlaps + DEPTH_WEIGHT * self.proof_depth

    @property
    def score(self) -> float:
        """Return the difficulty score.

        The hardest tier a proof needs sets the band (0-100 for T0,
        100-200 for T1, and so on), so a board that needs harder
        reasoning always scores higher. Within the band, ``raw_score``
        orders boards and saturates below the next band.

        Returns:
            Score in ``[TIER_BAND * max_tier, TIER_BAND * (max_tier + 1))``.
        """
        band = 0 if self.max_tier is None else int(self.max_tier)
        raw = self.raw_score
        return TIER_BAND * band + TIER_BAND * raw / (raw + SATURATION)


def proof_metrics(
    proof: Proof, grid: Grid, available: Sequence[int] = ()
) -> ProofMetrics:
    """Compute metrics for a proof.

    Args:
        proof: Proof.
        grid: Board geometry.
        available: Deductions offered per solver round.

    Returns:
        Metrics.
    """
    tiers = Counter(step.tier for step in proof.steps)
    rules = Counter(step.rule for step in proof.steps)
    graph = build_proof_graph(proof, grid)
    return ProofMetrics(
        steps_by_tier=MappingProxyType({t: tiers.get(t, 0) for t in Tier}),
        steps_by_rule=MappingProxyType({r: rules.get(r, 0) for r in Rule}),
        max_tier=max(tiers, default=None),
        deduction_count=sum(len(step.conclusions) for step in proof.steps),
        proof_depth=ProofGraphAnalyzer().analyze(graph).proof_depth,
        mean_available_deductions=(
            sum(available) / len(available) if available else 0.0
        ),
    )
