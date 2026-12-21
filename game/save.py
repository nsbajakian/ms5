"""Save and load games as JSON.

The request says how to rebuild the board. A generated board's request
holds its seed and difficulty, and is generated again. A board from the
editor holds its layout (and name) in place of the seed; it is solved
again and must still be no-guess. Either way the layout and the proof
must match what was saved.
"""

from __future__ import annotations

import json
from typing import Any

from board import OpeningPolicy
from generator import Difficulty, GenerationRequest, Generator
from proof import proof_digest
from solver import Rule, Tier

from .custom import CustomBoard, NotNoGuessError, verify
from .game import Game, GameStatus
from .moves import move_from_json, move_to_json

FORMAT_VERSION = 1


class SaveError(ValueError):
    """Raised when a save cannot be written or does not verify."""


def dumps(game: Game, now: float) -> str:
    """Serialize a started game.

    Args:
        game: Game to save.
        now: Current time in seconds.

    Returns:
        JSON text.

    Raises:
        SaveError: The game has not started, so there is no board yet.
    """
    generated = game.generated
    if generated is None:
        raise SaveError("Nothing to save before the first click")
    data = {
        "version": FORMAT_VERSION,
        "request": _request(game),
        "layout": sorted(generated.board.mines),
        "proof": proof_digest(generated.proof),
        "revealed": sorted(game.revealed),
        "flags": sorted(game.flags),
        "status": game.status.value,
        "exploded": game.exploded,
        "elapsed": game.elapsed(now),
    }
    # Written only with a complete history, so older saves still load
    # and a game continued from one never saves a partial record.
    if game.replayable:
        data["moves"] = [move_to_json(move) for move in game.moves]
    return json.dumps(data, indent=1)


def _request(game: Game) -> dict[str, Any]:
    # A generated board is saved as its seeded request; a board from the
    # editor as its layout, in place of the seed and the difficulty.
    generated = game.generated
    assert generated is not None  # checked by ``dumps``
    request = generated.request
    custom = game.custom
    if custom is not None:
        return {
            "width": request.width,
            "height": request.height,
            "mines": request.mines,
            "first_click": request.first_click,
            "policy": request.policy.value,
            "name": custom.board.name,
            "layout": sorted(custom.board.mines),
        }
    difficulty: dict[str, int | str] = {
        "max_tier": int(request.difficulty.max_tier),
        "min_top_steps": request.difficulty.min_top_steps,
        "min_overlap": request.difficulty.min_overlap,
    }
    # Maxima are written only when set, so saves without them keep the
    # original format (and still load).
    if request.difficulty.max_top_steps is not None:
        difficulty["max_top_steps"] = request.difficulty.max_top_steps
    if request.difficulty.max_overlap is not None:
        difficulty["max_overlap"] = request.difficulty.max_overlap
    if request.difficulty.focus is not None:
        difficulty["focus"] = request.difficulty.focus.value
        difficulty["min_focus_steps"] = request.difficulty.min_focus_steps
    return {
        "width": request.width,
        "height": request.height,
        "mines": request.mines,
        "first_click": request.first_click,
        "policy": request.policy.value,
        "seed": request.seed,
        "difficulty": difficulty,
    } | ({"hex": True} if request.hex else {})


def loads(text: str, now: float, generator: Generator | None = None) -> Game:
    """Restore a game, regenerating and verifying its board.

    Args:
        text: JSON produced by ``dumps``.
        now: Current time in seconds.
        generator: Generator to regenerate with; a default one if omitted.

    Returns:
        Restored game.

    Raises:
        SaveError: The save is malformed or does not match the
            regenerated board and proof.
    """
    try:
        data: dict[str, Any] = json.loads(text)
        if data["version"] != FORMAT_VERSION:
            raise SaveError(f"Unsupported save version {data['version']}")
        r = data["request"]
        custom = None
        if "layout" in r:
            custom = _custom_board(r)
            generated = verify(custom).generated
        else:
            generated = (generator or Generator()).generate(_seeded(r))
        if sorted(generated.board.mines) != data["layout"]:
            raise SaveError("Saved layout does not match the regenerated board")
        if proof_digest(generated.proof) != data["proof"]:
            raise SaveError("Saved proof does not match the regenerated proof")
        return Game.restore(
            generated,
            revealed=data["revealed"],
            flags=data["flags"],
            status=GameStatus(data["status"]),
            exploded=data["exploded"],
            started_at=now - float(data["elapsed"]),
            now=now,
            moves=[
                move_from_json(m, generated.board.grid.size)
                for m in data.get("moves", [])
            ],
            custom=custom,
        )
    except NotNoGuessError as error:
        raise SaveError(f"Saved board is not no-guess: {error}") from error
    except (KeyError, TypeError, ValueError) as error:
        if isinstance(error, SaveError):
            raise
        raise SaveError(f"Malformed save: {error}") from error


def _seeded(r: dict[str, Any]) -> GenerationRequest:
    d = r["difficulty"]
    return GenerationRequest(
        r["width"],
        r["height"],
        r["mines"],
        r["first_click"],
        Difficulty(
            Tier(d["max_tier"]),
            d["min_top_steps"],
            d["min_overlap"],
            d.get("max_top_steps"),
            d.get("max_overlap"),
            None if d.get("focus") is None else Rule(d["focus"]),
            d.get("min_focus_steps", 0),
        ),
        policy=OpeningPolicy(r["policy"]),
        seed=r["seed"],
        hex=_flag(r.get("hex", False)),
    )


def _flag(value: Any) -> bool:
    # A true-or-false field; anything else makes the save malformed.
    if type(value) is not bool:
        raise ValueError("hex must be true or false")
    return value


def _custom_board(r: dict[str, Any]) -> CustomBoard:
    # The request of a board from the editor: its layout, not a seed.
    board = CustomBoard.from_json(
        {
            "name": r["name"],
            "width": r["width"],
            "height": r["height"],
            "mines": r["layout"],
            "first_click": r["first_click"],
        }
    )
    if r["mines"] != len(board.mines) or r["policy"] != board.policy.value:
        raise SaveError("Saved request does not match its layout")
    return board
