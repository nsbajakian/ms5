from __future__ import annotations

from solver.models import Constraint, ConstraintSystem

from .frontier_region import FrontierRegion


class RegionDecomposer:
    """Split a constraint system into independent regions."""

    def decompose(self, constraints: ConstraintSystem) -> list[FrontierRegion]:
        """Split constraints into independent regions.

        Args:
            constraints: Constraint system to analyze.

        Returns:
            Independent frontier regions.
        """
        remaining: list[tuple[int, Constraint]] = list(
            enumerate(constraints.constraints)
        )

        regions: list[FrontierRegion] = []

        while remaining:
            start_index, start_constraint = remaining.pop()

            variables = set(start_constraint.variables)
            indexes = {start_index}

            changed = True

            while changed:
                changed = False

                keep: list[tuple[int, Constraint]] = []

                for index, constraint in remaining:
                    if variables & constraint.variables:
                        variables.update(constraint.variables)
                        indexes.add(index)
                        changed = True
                    else:
                        keep.append((index, constraint))

                remaining = keep

            regions.append(
                FrontierRegion(
                    variables=frozenset(variables),
                    constraint_indexes=frozenset(indexes),
                )
            )

        return regions
