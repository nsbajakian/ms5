"""Hex boards: generation, the hex presets and their budget."""

from __future__ import annotations

import pytest

from generator import HEX_PRESETS, GenerationRequest, Generator, Level
from generator.generate import GenerationFailed
from proof import ProofChecker


def _request(level: Level, seed: int = 1) -> GenerationRequest:
    p = HEX_PRESETS[level]
    click = (p.height // 2) * p.width + p.width // 2
    return GenerationRequest(
        p.width, p.height, p.mines, click, p.difficulty, seed=seed, hex=p.hex
    )


@pytest.mark.parametrize("level", list(Level))
def test_hex_levels_generate_checked_boards(level: Level) -> None:
    request = _request(level)
    generated = Generator().generate(request)
    assert generated.board.grid.hex and request.grid.hex
    ProofChecker().check(generated.board, generated.proof, request.policy)
    assert request.difficulty.floor_met(generated.proof.steps)


def test_hex_and_square_boards_differ() -> None:
    hex_request = _request(Level.BEGINNER)
    square = GenerationRequest(
        hex_request.width,
        hex_request.height,
        hex_request.mines,
        hex_request.first_click,
        hex_request.difficulty,
        seed=hex_request.seed,
    )
    generator = Generator()
    assert generator.generate(hex_request).board.grid != (
        generator.generate(square).board.grid
    )


def test_hex_requests_get_more_layouts() -> None:
    p = HEX_PRESETS[Level.EXPERT]
    # Too many mines to meet any floor: every layout fails.
    request = GenerationRequest(
        p.width, p.height, 300, 0, p.difficulty, seed=1, hex=True
    )
    with pytest.raises(GenerationFailed, match="No board after 8 layouts"):
        Generator(max_reseeds=1).generate(request)


def test_the_hex_presets_are_pinned() -> None:
    # Changing a preset changes every hex board of that level: decide it.
    table = {
        level.value: (
            p.width,
            p.height,
            p.mines,
            int(p.difficulty.max_tier),
            p.difficulty.min_top_steps,
            p.difficulty.min_overlap,
            p.difficulty.max_top_steps,
            p.difficulty.max_overlap,
            p.hex,
        )
        for level, p in HEX_PRESETS.items()
    }
    assert table == {
        "beginner": (9, 9, 10, 0, 0, 0, None, None, True),
        "intermediate": (16, 16, 44, 1, 1, 0, 2, 0, True),
        "advanced": (16, 16, 48, 1, 3, 0, None, None, True),
        "expert": (30, 16, 99, 2, 1, 0, None, None, True),
        "master": (30, 16, 99, 3, 1, 0, None, None, True),
    }
