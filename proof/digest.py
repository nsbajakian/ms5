from __future__ import annotations

import hashlib
import json

from solver import Proof


def proof_digest(proof: Proof) -> str:
    """Hash a proof canonically.

    Args:
        proof: Proof to hash.

    Returns:
        Hex SHA-256 of a canonical JSON encoding.
    """
    steps = [
        {
            "rule": step.rule.value,
            "premises": [
                [p.source.kind.value, p.source.cell, sorted(p.cells), p.mines]
                for p in step.premises
            ],
            "safe": sorted(step.safe),
            "mines": sorted(step.mines),
            "revealed": sorted(step.revealed),
        }
        for step in proof.steps
    ]
    text = json.dumps(
        {"first_click": proof.first_click, "steps": steps}, separators=(",", ":")
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
