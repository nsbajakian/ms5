"""Golden tests: fixed requests must keep producing the same boards.

Published boards, proofs and save files depend on generation being
reproducible, so these values are pinned. Optimizations (Numba, parallel
attempts, caching) must not change them.

To regenerate ``golden.json`` after a DELIBERATE change to generation or
to the save format, run from the repository root::

    python -m tests.generator.test_golden

and commit the new file. Doing so means old seeds produce different
boards and old save files no longer load: decide that on purpose.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from board import OpeningPolicy
from game import Game, dumps
from generator import PRESETS, GenerationRequest, Generator, Level
from proof import proof_digest

GOLDEN = Path(__file__).with_name("golden.json")
REGENERATE = (
    "Generation output changed. If this is deliberate, regenerate with "
    "`python -m tests.generator.test_golden` and commit golden.json; this "
    "changes the board for existing seeds and breaks existing save files."
)

# (level, seed, first click in a corner?, opening policy)
Case = tuple[Level, int, bool, OpeningPolicy]
OPENING, SAFE = OpeningPolicy.OPENING, OpeningPolicy.SAFE_CELL
CASES: tuple[Case, ...] = (
    (Level.BEGINNER, 0, False, OPENING),
    (Level.BEGINNER, 1, True, OPENING),
    (Level.BEGINNER, 2, False, SAFE),
    (Level.INTERMEDIATE, 0, True, OPENING),
    (Level.INTERMEDIATE, 1, False, OPENING),
    (Level.INTERMEDIATE, 2, False, SAFE),
    (Level.ADVANCED, 1, False, OPENING),
    (Level.ADVANCED, 3, True, OPENING),
    (Level.ADVANCED, 4, False, OPENING),  # needs three reseeds
    (Level.EXPERT, 0, True, OPENING),  # needs a reseed
    (Level.EXPERT, 1, False, OPENING),
    (Level.EXPERT, 2, False, SAFE),
    (Level.MASTER, 1, False, OPENING),
    (Level.MASTER, 2, True, OPENING),
    (Level.MASTER, 3, False, SAFE),
)


def case_key(case: Case) -> str:
    level, seed, corner, policy = case
    return f"{level.value}:{seed}:{'corner' if corner else 'centre'}:{policy.value}"


def request_for(case: Case) -> GenerationRequest:
    level, seed, corner, policy = case
    preset = PRESETS[level]
    click = 0 if corner else (preset.height // 2) * preset.width + preset.width // 2
    return GenerationRequest(
        preset.width,
        preset.height,
        preset.mines,
        click,
        preset.difficulty,
        policy=policy,
        seed=seed,
    )


def record(case: Case, generator: Generator) -> dict[str, Any]:
    """Generate one case and summarize everything that must not drift."""
    result = generator.generate(request_for(case))
    return {
        "mines": sorted(result.board.mines),
        "proof": proof_digest(result.proof),
        "steps": result.proof.step_count,
        "repairs": result.stats.repairs,
        "reseeds": result.stats.reseeds,
        "solves": result.stats.solves,
        "score": result.metrics().score,
    }


def golden_save() -> dict[str, Any]:
    """Save a finished Beginner game, without its elapsed time."""
    game = Game.for_level(Level.BEGINNER, seed=5)
    game.reveal(game.grid.cell(4, 4), 0.0)
    while not game.finished:
        game.auto_step(1.0)
    data: dict[str, Any] = json.loads(dumps(game, 2.0))
    del data["elapsed"]
    return data


def build() -> dict[str, Any]:
    """Compute the full golden data set."""
    generator = Generator()
    return {
        "cases": {case_key(case): record(case, generator) for case in CASES},
        "save": golden_save(),
    }


def load() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(GOLDEN.read_text(encoding="utf-8"))
    return data


@pytest.fixture(scope="module")
def parallel() -> Iterator[Generator]:
    generator = Generator(workers=2)
    generator.start()
    yield generator
    generator.close()


@pytest.mark.parametrize("case", CASES, ids=case_key)
def test_sequential_generation_matches_golden(case: Case) -> None:
    expected = load()["cases"][case_key(case)]
    assert record(case, Generator()) == expected, REGENERATE


def test_parallel_generation_matches_golden(parallel: Generator) -> None:
    golden = load()["cases"]
    for case in CASES:
        assert record(case, parallel) == golden[case_key(case)], REGENERATE


def test_cases_include_reseeds_and_big_boards() -> None:
    golden = load()["cases"]
    assert any(entry["reseeds"] > 0 for entry in golden.values())
    assert set(golden) == {case_key(case) for case in CASES}


def test_save_format_matches_golden() -> None:
    assert golden_save() == load()["save"], REGENERATE


if __name__ == "__main__":
    GOLDEN.write_text(
        json.dumps(build(), separators=(",", ":"), sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {GOLDEN}")
