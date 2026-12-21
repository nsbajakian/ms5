from __future__ import annotations

import pytest

from board import OpeningPolicy
from game.codes import (
    ALPHABET,
    PREFIX,
    CodeError,
    _render,
    layout_code,
    read_code,
    request_code,
)
from game.custom import CustomBoard
from game.training import DRILLS
from generator import HEX_PRESETS, PRESETS, Difficulty, GenerationRequest, Level
from solver import Rule, Tier


def _level(level: Level, click: int = 5, seed: int = 123) -> GenerationRequest:
    p = PRESETS[level]
    return GenerationRequest(p.width, p.height, p.mines, click, p.difficulty, seed=seed)


@pytest.mark.parametrize("level", list(Level))
def test_level_codes_round_trip(level: Level) -> None:
    request = _level(level, seed=(1 << 64) - 1)
    code = request_code(request)
    assert code.startswith(f"{PREFIX}-")
    assert len(code.replace("-", "")) == len(PREFIX) + 24
    assert read_code(code) == request


def test_drill_codes_keep_the_whole_request() -> None:
    preset = next(iter(DRILLS.values())).preset
    request = GenerationRequest(
        preset.width, preset.height, preset.mines, 0, preset.difficulty, seed=9
    )
    assert read_code(request_code(request)) == request


def test_seeded_codes_keep_every_difficulty_field() -> None:
    difficulty = Difficulty(Tier.T2, 3, 1, 9, 4, Rule.REGION, 2)
    request = GenerationRequest(
        20, 10, 30, 42, difficulty, policy=OpeningPolicy.SAFE_CELL, seed=7
    )
    assert read_code(request_code(request)) == request


def test_a_level_board_with_another_policy_is_a_seeded_code() -> None:
    p = PRESETS[Level.BEGINNER]
    request = GenerationRequest(
        p.width,
        p.height,
        p.mines,
        0,
        p.difficulty,
        policy=OpeningPolicy.SAFE_CELL,
        seed=1,
    )
    code = request_code(request)
    assert len(code.replace("-", "")) > len(PREFIX) + 24
    assert read_code(code) == request


@pytest.mark.parametrize("seed", ["text", -1, 1 << 64])
def test_seeds_that_cannot_be_written(seed: int | str) -> None:
    request = _level(Level.BEGINNER)
    with pytest.raises(CodeError, match="seed"):
        request_code(
            GenerationRequest(
                request.width,
                request.height,
                request.mines,
                0,
                request.difficulty,
                seed=seed,
            )
        )


def test_a_request_too_large_for_the_format() -> None:
    request = GenerationRequest(300, 2, 1, 0, Difficulty(Tier.T0), seed=1)
    with pytest.raises(CodeError, match="fit"):
        request_code(request)


def test_layout_codes_round_trip() -> None:
    board = CustomBoard("Smile ☺", 7, 5, frozenset({0, 8, 34}), 17)
    assert read_code(layout_code(board)) == board


def test_codes_are_read_loosely() -> None:
    request = _level(Level.EXPERT)
    code = request_code(request)
    body = code.removeprefix(f"{PREFIX}-")
    assert read_code(f"  {body.lower()}  ") == request
    assert read_code(body.replace("-", " ")) == request
    swapped = body.replace("1", "l").replace("0", "o")
    assert read_code(swapped) == request


def test_a_mistyped_code_is_refused() -> None:
    code = request_code(_level(Level.EXPERT))
    last = code[-1]
    wrong = code[:-1] + ALPHABET[(ALPHABET.index(last) + 1) % 32]
    with pytest.raises(CodeError, match="mistyped"):
        read_code(wrong)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "Paste"),
        ("MS5-", "Paste"),
        ("MS5-ABCU", "cannot hold 'U'"),
        ("MS5-0000", "incomplete"),
        ("MS5-00000000", "incomplete"),
    ],
)
def test_texts_that_are_not_codes(text: str, message: str) -> None:
    with pytest.raises(CodeError, match=message):
        read_code(text)


def test_a_truncated_code_is_refused() -> None:
    code = request_code(_level(Level.EXPERT))
    with pytest.raises(CodeError, match="incomplete"):
        read_code(code[:-1])


def test_padding_bits_must_be_zero() -> None:
    code = _render(bytes([0, 0, 0, 0]))
    first = code.removeprefix(f"{PREFIX}-")[0]
    padded = f"{PREFIX}-" + ALPHABET[ALPHABET.index(first) | 16] + code[5:]
    with pytest.raises(CodeError, match="incomplete"):
        read_code(padded)


def test_another_version_is_refused() -> None:
    with pytest.raises(CodeError, match="different version"):
        read_code(_render(bytes([0, 0]), version=2))


@pytest.mark.parametrize(
    "body",
    [
        bytes([0, 9, 0, 0]),  # unknown level, short
        bytes([0, 99]) + bytes(10),  # level index past the levels
        bytes([1]) + bytes(5),  # seeded, short
        bytes([2, 3, 3, 0, 0, 0]),  # layout without its mine bits
        bytes([2, 3, 3, 0, 0, 5, 65]) + bytes(2),  # name longer than the data
        bytes([2, 1, 3, 0, 0, 0, 0]),  # a side of one cell
    ],
)
def test_bodies_that_name_no_board(body: bytes) -> None:
    with pytest.raises(CodeError, match="does not name a board"):
        read_code(_render(body))


def test_an_unknown_kind_is_refused() -> None:
    with pytest.raises(CodeError, match="kind"):
        read_code(_render(bytes([7, 0])))


@pytest.mark.parametrize("level", list(Level))
def test_hex_level_codes_round_trip(level: Level) -> None:
    p = HEX_PRESETS[level]
    request = GenerationRequest(
        p.width, p.height, p.mines, 3, p.difficulty, seed=8, hex=True
    )
    code = request_code(request)
    assert len(code.replace("-", "")) == len(PREFIX) + 24
    assert read_code(code) == request
    assert code != request_code(_level(level, click=3, seed=8))


def test_hex_seeded_codes_round_trip() -> None:
    request = GenerationRequest(
        12,
        7,
        9,
        5,
        Difficulty(Tier.T1),
        policy=OpeningPolicy.SAFE_CELL,
        seed=2,
        hex=True,
    )
    assert read_code(request_code(request)) == request
