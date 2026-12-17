"""Name the assists that make a game count as assisted.

The statistics record which assists a game used, not only that one was
used. Some members are reserved for practice features still being
built (the hint ladder and the safety check).
"""

from __future__ import annotations

from enum import StrEnum


class AssistKind(StrEnum):
    """One kind of help a game can have had."""

    LOADED = "loaded"
    HINT_REGION = "hint_region"
    HINT_RULE = "hint_rule"
    HINT_CELL = "hint_cell"
    AUTO_STEP = "auto_step"
    PROBABILITIES = "probabilities"
    PROOF = "proof"
    UNDO = "undo"
    SAFETY_CHECK = "safety_check"
    WHY_NOT = "why_not"
    FLAG_CHECK = "flag_check"
