from __future__ import annotations

from generator import HEX_PRESETS, PRESETS, GenerationRequest, Level


def level_for(request: GenerationRequest) -> Level | None:
    """Find the preset level a generation request was made for.

    A hex request is matched against the hex presets, a square one
    against the square presets.

    Args:
        request: Generation request, e.g. from a loaded save.

    Returns:
        The level whose size, mine count, difficulty and shape all
        match, or None for a custom board.
    """
    key = (request.width, request.height, request.mines, request.difficulty)
    presets = HEX_PRESETS if request.hex else PRESETS
    for level, preset in presets.items():
        if (preset.width, preset.height, preset.mines, preset.difficulty) == key:
            return level
    return None
