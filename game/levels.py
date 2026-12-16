from __future__ import annotations

from generator import PRESETS, GenerationRequest, Level


def level_for(request: GenerationRequest) -> Level | None:
    """Find the preset level a generation request was made for.

    Args:
        request: Generation request, e.g. from a loaded save.

    Returns:
        The level whose size, mine count and difficulty all match, or
        None for a custom board.
    """
    key = (request.width, request.height, request.mines, request.difficulty)
    for level, preset in PRESETS.items():
        if (preset.width, preset.height, preset.mines, preset.difficulty) == key:
            return level
    return None
