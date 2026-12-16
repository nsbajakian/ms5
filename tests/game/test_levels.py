from __future__ import annotations

from game import level_for
from generator import PRESETS, Difficulty, GenerationRequest, Level
from solver import Tier


def test_level_for_matches_every_preset() -> None:
    for level, preset in PRESETS.items():
        request = GenerationRequest(
            preset.width, preset.height, preset.mines, 0, preset.difficulty
        )
        assert level_for(request) is level


def test_level_for_custom_board_is_none() -> None:
    beginner = PRESETS[Level.BEGINNER]
    custom = GenerationRequest(
        beginner.width, beginner.height, 11, 0, beginner.difficulty
    )
    assert level_for(custom) is None
    other = GenerationRequest(9, 9, 10, 0, Difficulty(Tier.T3))
    assert level_for(other) is None
