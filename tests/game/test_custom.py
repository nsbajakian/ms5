from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from board import OpeningPolicy
from game import Game, GameStatus, SaveError, dumps, loads
from game.custom import (
    BOARDS_VERSION,
    CUSTOM_DIFFICULTY,
    MAX_SIDE,
    NAME_LIMIT,
    BoardLibrary,
    CustomBoard,
    NotNoGuessError,
    boards_path,
    check,
    verify,
)
from game.history import Mode, ModeKind
from generator import Level
from proof import ProofChecker, ProofError
from solver import Rule

# No-guess with Full at most; the first click is an opening.
SIMPLE = CustomBoard("Simple", 5, 5, frozenset({4, 20}), 12)
# No-guess, needing Global; the first click is a plain safe cell.
GLOBAL = CustomBoard("Global", 6, 4, frozenset({13}), 18)
# One Full step after the opening.
ONE_STEP = CustomBoard("One step", 6, 2, frozenset({0, 6}), 3)
# The solver stops after one step, with cells it never reaches.
STUCK = CustomBoard("Stuck", 5, 5, frozenset({2, 10, 12, 14, 19, 22, 24}), 4)
# A 50/50 beside the opening: stuck at once, nothing out of reach.
PAIR = CustomBoard("Pair", 2, 2, frozenset({3}), 0)
EMPTY = CustomBoard("Empty", 3, 3, frozenset(), 4)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"name": ""}, "name"),
        ({"name": " x"}, "name"),
        ({"name": "x" * (NAME_LIMIT + 1)}, "at most"),
        ({"name": "a\tb"}, "line breaks"),
        ({"width": 1}, "A side"),
        ({"height": MAX_SIDE + 1}, "A side"),
        ({"mines": frozenset({25})}, "off the board"),
        ({"first_click": 25}, "off the board"),
        ({"first_click": 4}, "cannot be a mine"),
    ],
)
def test_unusable_boards_are_refused(changes: dict[str, Any], message: str) -> None:
    fields: dict[str, Any] = SIMPLE.to_json() | {"mines": SIMPLE.mines} | changes
    with pytest.raises(ValueError, match=message):
        CustomBoard(**fields)


def test_a_board_knows_its_policy_mode_and_request() -> None:
    assert SIMPLE.policy is OpeningPolicy.OPENING
    assert GLOBAL.policy is OpeningPolicy.SAFE_CELL
    assert SIMPLE.mode == Mode(ModeKind.CUSTOM, "Simple")
    assert SIMPLE.mode.key == "custom:Simple"
    request = GLOBAL.request()
    assert (request.width, request.height, request.mines) == (6, 4, 1)
    assert request.first_click == 18 and request.policy is OpeningPolicy.SAFE_CELL
    assert request.difficulty == CUSTOM_DIFFICULTY
    assert SIMPLE.renamed("Other").name == "Other"
    assert SIMPLE.renamed("Other").mines == SIMPLE.mines


def test_boards_round_trip_through_json() -> None:
    data = SIMPLE.to_json()
    assert data["mines"] == [4, 20]
    assert CustomBoard.from_json(json.loads(json.dumps(data))) == SIMPLE


@pytest.mark.parametrize(
    "changes", [{"name": 3}, {"width": "5"}, {"mines": [4, 2.0]}, {"width": True}]
)
def test_boards_from_json_need_the_right_types(changes: dict[str, Any]) -> None:
    with pytest.raises(TypeError):
        CustomBoard.from_json(SIMPLE.to_json() | changes)


def test_a_no_guess_board_names_its_highest_rule() -> None:
    verdict = check(SIMPLE)
    assert verdict.no_guess and verdict.verified is not None
    assert verdict.hardest is Rule.FULL
    assert verdict.stuck == frozenset() and verdict.unreached == frozenset()
    assert verdict.describe() == (
        "No-guess. The highest rule it needs is Full (tier 0); the proof has "
        f"{len(verdict.proof.steps)} steps."
    )
    generated = verdict.verified.generated
    assert generated.board == SIMPLE.board
    assert generated.proof == verdict.proof
    assert generated.request == SIMPLE.request()
    assert generated.stats.solves == 1
    ProofChecker().check(SIMPLE.board, generated.proof, SIMPLE.policy)


def test_the_highest_rule_is_the_highest_tier() -> None:
    verdict = check(GLOBAL)
    assert verdict.hardest is Rule.GLOBAL
    assert "Global (tier 3)" in verdict.describe()
    assert check(ONE_STEP).describe().endswith("the proof has 1 step.")


def test_a_board_the_first_click_opens() -> None:
    verdict = check(EMPTY)
    assert verdict.no_guess and verdict.hardest is None
    assert verdict.describe() == "No-guess: the first click opens the whole board."


def test_a_stuck_board_shows_where_the_solver_stops() -> None:
    verdict = check(STUCK)
    assert not verdict.no_guess and verdict.verified is None
    assert verdict.stuck == {2, 7, 13, 14}
    assert verdict.unreached == frozenset(verdict.state.unknown) - verdict.stuck
    assert verdict.unreached and not verdict.opened & verdict.unreached
    assert verdict.describe().startswith(
        "Not no-guess: the solver gets stuck after 1 step, with "
    )
    assert verdict.describe().endswith("it never reaches the shaded ones.")
    pair = check(PAIR)
    assert pair.stuck == {1, 2, 3} and not pair.unreached
    assert pair.hardest is None
    assert pair.describe() == (
        "Not no-guess: the solver gets stuck after 0 steps, with 3 cells "
        "undecided. It stops at the outlined cells."
    )


def test_a_failing_proof_check_is_an_error() -> None:
    class Refuses(ProofChecker):
        def check(self, *_args: object) -> None:
            raise ProofError("no")

    with pytest.raises(ProofError):
        check(SIMPLE, Refuses())


def test_verify_refuses_boards_that_need_a_guess() -> None:
    assert verify(SIMPLE).board == SIMPLE
    with pytest.raises(NotNoGuessError, match="'Stuck' needs a guess"):
        verify(STUCK)


# The library.


def test_the_library_lives_beside_the_statistics(tmp_path: Path) -> None:
    assert boards_path(tmp_path / "stats.json") == tmp_path / "boards.json"


def test_the_library_saves_replaces_and_removes(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "boards.json"
    library = BoardLibrary(path)
    assert library.names == [] and library.get("Simple") is None
    library.put(SIMPLE)
    library.put(GLOBAL.renamed("apple"))
    library.put(STUCK)
    assert library.names == ["apple", "Simple", "Stuck"]
    library.put(GLOBAL.renamed("Simple"))
    again = BoardLibrary(path)
    assert again.get("Simple") == GLOBAL.renamed("Simple")
    assert again.names == ["apple", "Simple", "Stuck"]
    assert again.remove("Stuck")
    assert not again.remove("Stuck")
    assert BoardLibrary(path).names == ["apple", "Simple"]


def test_a_failed_write_changes_nothing(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("", encoding="utf-8")
    library = BoardLibrary(blocker / "boards.json")
    with pytest.raises(OSError):
        library.put(SIMPLE)
    assert library.names == []


@pytest.mark.parametrize(
    "text",
    [
        "{",
        json.dumps({"version": BOARDS_VERSION + 1, "boards": []}),
        json.dumps({"version": BOARDS_VERSION, "boards": [{"name": "x"}]}),
        json.dumps({"version": BOARDS_VERSION}),
    ],
)
def test_a_bad_library_file_gives_no_boards(tmp_path: Path, text: str) -> None:
    path = tmp_path / "boards.json"
    path.write_text(text, encoding="utf-8")
    assert BoardLibrary(path).names == []


# Playing a custom board.


def test_a_custom_game_starts_only_at_its_first_click() -> None:
    verified = verify(SIMPLE)
    game = Game.for_custom(verified)
    assert game.custom is verified
    assert game.start_cell == 12
    assert game.mines_left == 2
    assert game.reveal(0, 1.0) == frozenset()
    assert game.status is GameStatus.READY and game.generated is None
    assert game.reveal(12, 2.0)
    assert game.generated is verified.generated
    assert game.start_cell is None
    while not game.finished:
        game.auto_step(3.0)
    assert game.status is GameStatus.WON


def test_a_generated_game_has_no_start_cell() -> None:
    game = Game.for_level(Level.BEGINNER)
    assert game.custom is None and game.start_cell is None


def _played(board: CustomBoard = GLOBAL) -> Game:
    game = Game.for_custom(verify(board))
    game.reveal(board.first_click, 10.0)
    return game


def test_a_custom_save_holds_its_layout_in_place_of_a_seed() -> None:
    game = _played()
    data = json.loads(dumps(game, 20.0))
    assert data["request"] == {
        "width": 6,
        "height": 4,
        "mines": 1,
        "first_click": 18,
        "policy": "safe_cell",
        "name": "Global",
        "layout": [13],
    }
    restored = loads(dumps(game, 20.0), now=100.0)
    custom = restored.custom
    assert custom is not None and custom.board == GLOBAL
    assert restored.board == game.board
    assert dict(restored.revealed) == dict(game.revealed)
    assert restored.moves == game.moves
    assert restored.elapsed(100.0) == pytest.approx(10.0)


def _custom_save(**request: object) -> str:
    data = json.loads(dumps(_played(), 20.0))
    data["request"].update(request)
    return json.dumps(data)


@pytest.mark.parametrize(
    ("request_changes", "message"),
    [
        ({"mines": 2}, "does not match its layout"),
        ({"policy": "opening"}, "does not match its layout"),
        ({"layout": [19]}, "Saved layout does not match"),
        ({"layout": [18]}, "Malformed"),  # on the first click
        ({"name": ""}, "Malformed"),
        ({"layout": "13"}, "Malformed"),
    ],
)
def test_bad_custom_saves_are_refused(
    request_changes: dict[str, object], message: str
) -> None:
    with pytest.raises(SaveError, match=message):
        loads(_custom_save(**request_changes), now=0.0)


def test_a_saved_board_must_still_be_no_guess() -> None:
    game = Game.for_custom(verify(SIMPLE))
    game.reveal(12, 0.0)
    data = json.loads(dumps(game, 1.0))
    data["request"].update(
        width=5, height=5, mines=7, layout=sorted(STUCK.mines), first_click=4
    )
    with pytest.raises(SaveError, match="not no-guess"):
        loads(json.dumps(data), now=0.0)


def test_a_custom_save_must_match_its_layout_and_proof() -> None:
    data = json.loads(dumps(_played(), 20.0))
    data["proof"] = "0" * 64
    with pytest.raises(SaveError, match="proof"):
        loads(json.dumps(data), now=0.0)
