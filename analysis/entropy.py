from __future__ import annotations

import math


def entropy(probability: float) -> float:
    """Compute Shannon entropy for a Bernoulli variable.

    Args:
        probability: Event probability.

    Returns:
        Shannon entropy in bits.

    Raises:
        ValueError: Probability is outside [0.0, 1.0].
    """
    if not 0.0 <= probability <= 1.0:
        raise ValueError("Probability must be within [0.0, 1.0]")

    if probability in (0.0, 1.0):
        return 0.0

    return -(
        probability * math.log2(probability)
        + (1.0 - probability) * math.log2(1.0 - probability)
    )
