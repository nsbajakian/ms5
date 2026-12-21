"""Board codes: a short text that names a board, to copy and paste.

A code is binary data in Crockford's base32 (digits and capitals
without I, L, O and U), prefixed with ``MS5-`` and grouped in fours.
Reading ignores case, dashes and spaces, and reads I and L as 1 and O
as 0. The data ends with a 16-bit check, so a mistyped code is refused
rather than read as another board.

There are three kinds:

- *level*: a level's board, square or hex: the level, the first click
  and the seed (24 characters).
- *seeded*: any other generated board (a drill, a ladder rung): the
  whole request, with its difficulty.
- *layout*: a board from the editor: its size, first click, name and
  every mine. These are longer, a bit per cell.

A generated board is rebuilt from its seed, so a code names the same
board only in versions that generate the same boards (the golden tests
pin that).
"""

from __future__ import annotations

import struct
import zlib
from typing import Final

from board import OpeningPolicy
from generator import HEX_PRESETS, PRESETS, Difficulty, GenerationRequest, Level
from solver import Rule, Tier

from .custom import CustomBoard
from .levels import level_for

PREFIX: Final = "MS5"
VERSION: Final = 1
ALPHABET: Final = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_READ: Final = {c: i for i, c in enumerate(ALPHABET)} | {"I": 1, "L": 1, "O": 0}
_KIND_LEVEL: Final = 0
_KIND_SEEDED: Final = 1
_KIND_LAYOUT: Final = 2
_NONE: Final = 255
_LEVELS: Final = tuple(Level)
_POLICIES: Final = tuple(OpeningPolicy)
_RULES: Final = tuple(Rule)
_SEED_LIMIT: Final = 1 << 64
# Set in the level byte of a level code, or the policy byte of a seeded
# one, for a hex board.
_HEX: Final = 0x80


class CodeError(ValueError):
    """Raised when a board has no code, or a text is not a valid code."""


def request_code(request: GenerationRequest) -> str:
    """Return the code of a generated board.

    Args:
        request: The request the board was generated from.

    Returns:
        A level code when the request is a level's, else a seeded code.

    Raises:
        CodeError: The seed is not a whole number from 0 to 2**64 - 1 (a
            test's text seed), or a field does not fit the format.
    """
    seed = request.seed
    if not isinstance(seed, int) or not 0 <= seed < _SEED_LIMIT:
        raise CodeError("This board's seed cannot be written as a code.")
    level = level_for(request) if request.policy is OpeningPolicy.OPENING else None
    shape = _HEX if request.hex else 0
    try:
        if level is not None:
            index = _LEVELS.index(level) | shape
            body = struct.pack(">BBHQ", _KIND_LEVEL, index, request.first_click, seed)
        else:
            d = request.difficulty
            body = struct.pack(
                ">BBBHHBQBBBBBBB",
                _KIND_SEEDED,
                request.width,
                request.height,
                request.mines,
                request.first_click,
                _POLICIES.index(request.policy) | shape,
                seed,
                int(d.max_tier),
                d.min_top_steps,
                d.min_overlap,
                _NONE if d.max_top_steps is None else d.max_top_steps,
                _NONE if d.max_overlap is None else d.max_overlap,
                _NONE if d.focus is None else _RULES.index(d.focus),
                d.min_focus_steps,
            )
    except struct.error as error:
        raise CodeError("This board does not fit in a code.") from error
    return _render(body)


def layout_code(board: CustomBoard) -> str:
    """Return the code of a board from the editor.

    Args:
        board: The board.

    Returns:
        A layout code, with the board's name.
    """
    name = board.name.encode("utf-8")
    bits = bytearray((board.width * board.height + 7) // 8)
    for cell in board.mines:
        bits[cell // 8] |= 1 << (cell % 8)
    body = struct.pack(
        ">BBBHB", _KIND_LAYOUT, board.width, board.height, board.first_click, len(name)
    )
    return _render(body + name + bytes(bits))


def read_code(text: str) -> GenerationRequest | CustomBoard:
    """Read a code.

    Args:
        text: The code, as pasted: case, dashes, spaces and the ``MS5``
            prefix are optional.

    Returns:
        The request of a generated board, or the board from the editor.

    Raises:
        CodeError: The text is not a code this version can read; the
            message is for the player.
    """
    data = _parse(text)
    kind, body = data[0], data[1:]
    try:
        if kind == _KIND_LEVEL:
            return _read_level(body)
        if kind == _KIND_SEEDED:
            return _read_seeded(body)
        if kind == _KIND_LAYOUT:
            return _read_layout(body)
    except (struct.error, IndexError, ValueError) as error:
        raise CodeError(f"This code does not name a board: {error}") from error
    raise CodeError("This code is of a kind this version cannot read.")


def _read_level(body: bytes) -> GenerationRequest:
    index, first_click, seed = struct.unpack(">BHQ", body)
    presets = HEX_PRESETS if index & _HEX else PRESETS
    preset = presets[_LEVELS[index & ~_HEX]]
    return GenerationRequest(
        preset.width,
        preset.height,
        preset.mines,
        first_click,
        preset.difficulty,
        seed=seed,
        hex=preset.hex,
    )


def _read_seeded(body: bytes) -> GenerationRequest:
    (
        width,
        height,
        mines,
        first_click,
        policy,
        seed,
        max_tier,
        min_top,
        min_overlap,
        max_top,
        max_overlap,
        focus,
        min_focus,
    ) = struct.unpack(">BBHHBQBBBBBBB", body)
    difficulty = Difficulty(
        Tier(max_tier),
        min_top,
        min_overlap,
        None if max_top == _NONE else max_top,
        None if max_overlap == _NONE else max_overlap,
        None if focus == _NONE else _RULES[focus],
        min_focus,
    )
    return GenerationRequest(
        width,
        height,
        mines,
        first_click,
        difficulty,
        policy=_POLICIES[policy & ~_HEX],
        seed=seed,
        hex=bool(policy & _HEX),
    )


def _read_layout(body: bytes) -> CustomBoard:
    width, height, first_click, length = struct.unpack(">BBHB", body[:5])
    name = body[5 : 5 + length].decode("utf-8")
    bits = body[5 + length :]
    if len(name.encode("utf-8")) != length or len(bits) != (width * height + 7) // 8:
        raise ValueError("its length does not match its size")
    mines = frozenset(
        cell for cell in range(width * height) if bits[cell // 8] >> (cell % 8) & 1
    )
    return CustomBoard(name, width, height, mines, first_click)


def _check(data: bytes) -> bytes:
    return struct.pack(">H", zlib.crc32(data) & 0xFFFF)


def _render(body: bytes, version: int = VERSION) -> str:
    data = bytes([version]) + body
    data += _check(data)
    number = int.from_bytes(data, "big")
    length = (len(data) * 8 + 4) // 5
    digits = "".join(ALPHABET[number >> (5 * i) & 31] for i in reversed(range(length)))
    groups = [digits[i : i + 4] for i in range(0, len(digits), 4)]
    return "-".join([PREFIX, *groups])


def _parse(text: str) -> bytes:
    cleaned = "".join(text.split()).replace("-", "").upper()
    if cleaned.startswith(PREFIX):
        cleaned = cleaned[len(PREFIX) :]
    if not cleaned:
        raise CodeError("Paste a board code (it starts with MS5-).")
    try:
        number = 0
        for char in cleaned:
            number = number << 5 | _READ[char]
    except KeyError as error:
        raise CodeError(f"A board code cannot hold {error.args[0]!r}.") from None
    # The digits hold whole bytes, padded with zero bits at the front.
    size = len(cleaned) * 5 // 8
    if size < 4 or (size * 8 + 4) // 5 != len(cleaned) or number >> (size * 8):
        raise CodeError("This code is incomplete or mistyped.")
    data = number.to_bytes(size, "big")
    if _check(data[:-2]) != data[-2:]:
        raise CodeError("This code is incomplete or mistyped.")
    if data[0] != VERSION:
        raise CodeError("This code is from a different version of the game.")
    return data[1:-2]
