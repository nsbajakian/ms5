from __future__ import annotations

from generator.proof_step import ProofStep
from solver.models import Constraint


def zero_rule(constraint: Constraint) -> ProofStep | None:
    """Apply the zero rule.

    Args:
        constraint: Constraint to evaluate.

    Returns:
        Generated proof step if applicable; otherwise None.
    """
    if constraint.total != 0:
        return None

    return ProofStep(
        rule="Zero",
        inputs=tuple(sorted(constraint.variables)),
        outputs=tuple(sorted(constraint.variables)),
    )


def full_rule(constraint: Constraint) -> ProofStep | None:
    """Apply the full rule.

    Args:
        constraint: Constraint to evaluate.

    Returns:
        Generated proof step if applicable; otherwise None.
    """
    if constraint.total != constraint.size:
        return None

    return ProofStep(
        rule="Full",
        inputs=tuple(sorted(constraint.variables)),
        outputs=tuple(sorted(constraint.variables)),
    )


def subset_rule(smaller: Constraint, larger: Constraint) -> ProofStep | None:
    """Apply subset deduction logic.

    Args:
        smaller: Candidate subset constraint.
        larger: Candidate superset constraint.

    Returns:
        Derived proof step if a deduction exists;
        otherwise None.
    """
    if smaller.variables == larger.variables:
        return None

    if not smaller.variables < larger.variables:
        return None

    difference = larger.variables - smaller.variables

    if smaller.total == larger.total:
        return ProofStep(
            rule="SubsetSafe",
            inputs=(*sorted(smaller.variables), *sorted(larger.variables)),
            outputs=tuple(sorted(difference)),
        )

    if larger.total - smaller.total == len(difference):
        return ProofStep(
            rule="SubsetMine",
            inputs=(*sorted(smaller.variables), *sorted(larger.variables)),
            outputs=tuple(sorted(difference)),
        )

    return None


def overlap_rule(left: Constraint, right: Constraint) -> list[ProofStep]:
    """Apply overlap deduction logic.

    Args:
        left: First constraint.
        right: Second constraint.

    Returns:
        Generated overlap deductions.
    """
    overlap = left.variables & right.variables

    if not overlap:
        return []

    left_only = left.variables - overlap
    right_only = right.variables - overlap

    if not left_only or not right_only:
        return []

    steps: list[ProofStep] = []

    overlap_min = max(0, left.total - len(left_only), right.total - len(right_only))

    overlap_max = min(len(overlap), left.total, right.total)

    #
    # Left-only mines forced.
    #
    if left.total - overlap_max == len(left_only):
        steps.append(
            ProofStep(
                rule="OverlapMine",
                inputs=(*sorted(left.variables), *sorted(right.variables)),
                outputs=tuple(sorted(left_only)),
            )
        )

    #
    # Left-only safe forced.
    #
    if left.total - overlap_min == 0:
        steps.append(
            ProofStep(
                rule="OverlapSafe",
                inputs=(*sorted(left.variables), *sorted(right.variables)),
                outputs=tuple(sorted(left_only)),
            )
        )

    #
    # Right-only mines forced.
    #
    if right.total - overlap_max == len(right_only):
        steps.append(
            ProofStep(
                rule="OverlapMine",
                inputs=(*sorted(left.variables), *sorted(right.variables)),
                outputs=tuple(sorted(right_only)),
            )
        )

    #
    # Right-only safe forced.
    #
    if right.total - overlap_min == 0:
        steps.append(
            ProofStep(
                rule="OverlapSafe",
                inputs=(*sorted(left.variables), *sorted(right.variables)),
                outputs=tuple(sorted(right_only)),
            )
        )

    return steps
