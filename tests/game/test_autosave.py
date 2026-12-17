from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from game import Game, SaveError
from game.assists import AssistKind
from game.autosave import (
    AUTOSAVE_VERSION,
    autosave_path,
    discard_autosave,
    read_autosave,
    write_autosave,
)
from game.history import Mode, ModeKind
from game.training import DRILLS, RUNGS
from generator import Generator, Level
from solver import Rule


def started(seed: int = 3) -> Game:
    game = Game.for_level(Level.BEGINNER, seed=seed, generator=Generator())
    game.reveal(40, 10.0)
    return game


def written(tmp_path: Path, game: Game, **changes: Any) -> Path:
    # An autosave of ``game``, with some of its fields changed.
    path = tmp_path / "autosave.json"
    write_autosave(path, game, 52.0, Mode.of_level(Level.BEGINNER), ())
    data = json.loads(path.read_text(encoding="utf-8"))
    for key, value in changes.items():
        if key.startswith("save_"):
            data["save"][key.removeprefix("save_")] = value
        else:
            data[key] = value
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_the_autosave_lives_next_to_the_statistics(tmp_path: Path) -> None:
    assert autosave_path(tmp_path / "stats.json") == tmp_path / "autosave.json"


def test_an_autosave_round_trips(tmp_path: Path) -> None:
    game = started()
    board = game.board
    assert board is not None
    flag = next(c for c in game.grid.cells() if c not in game.revealed)
    game.toggle_flag(flag, 20.0)
    path = tmp_path / "sub" / "autosave.json"
    assists = [AssistKind.HINT_CELL, AssistKind.PROOF, AssistKind.PROOF]
    write_autosave(path, game, 52.0, Mode.of_level(Level.BEGINNER), assists)
    offer = read_autosave(path)
    assert offer is not None
    assert offer.mode == Mode.of_level(Level.BEGINNER)
    assert offer.level is Level.BEGINNER and offer.drill is None
    assert offer.assists == {AssistKind.HINT_CELL, AssistKind.PROOF}
    assert offer.seconds == 42.0
    assert offer.opened == len(game.revealed)
    assert offer.moves == game.moves
    assert offer.board is not None
    assert offer.board.mines == tuple(sorted(board.mines))
    assert offer.board.first_click == 40
    assert offer.describe() == (
        f"An unfinished Beginner game: 42 seconds, {len(game.revealed)} cells open."
    )
    assert json.loads(offer.save)["flags"] == [flag]


def test_nothing_to_autosave_before_the_first_click(tmp_path: Path) -> None:
    game = Game.for_level(Level.BEGINNER, generator=Generator())
    with pytest.raises(SaveError):
        write_autosave(tmp_path / "a.json", game, 0.0, None, ())


def test_no_file_means_no_autosave(tmp_path: Path) -> None:
    assert read_autosave(tmp_path / "autosave.json") is None


def test_an_unreadable_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(SaveError, match="Unreadable autosave"):
        read_autosave(tmp_path)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"version": AUTOSAVE_VERSION + 1}, "Unsupported autosave version"),
        ({"mode": 3}, "Malformed"),
        ({"mode": "nonsense:x"}, "Malformed"),
        ({"mode": "level:giant"}, "Malformed"),
        ({"mode": "drill:Guess"}, "Malformed"),
        ({"mode": "rung:99"}, "Malformed"),
        ({"mode": "custom:"}, "Malformed"),
        ({"assists": ["luck"]}, "Malformed"),
        ({"save_elapsed": -1}, "Malformed"),
        ({"save_moves": [["reveal"]]}, "Malformed"),
    ],
)
def test_malformed_autosaves_are_errors(
    tmp_path: Path, changes: dict[str, Any], message: str
) -> None:
    path = written(tmp_path, started(), **changes)
    with pytest.raises(SaveError, match=message):
        read_autosave(path)


def test_text_that_is_not_json_is_malformed(tmp_path: Path) -> None:
    path = tmp_path / "autosave.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(SaveError, match="Malformed"):
        read_autosave(path)


def test_a_save_without_moves_gives_a_pruned_record(tmp_path: Path) -> None:
    path = written(tmp_path, started())
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["save"]["moves"]
    path.write_text(json.dumps(data), encoding="utf-8")
    offer = read_autosave(path)
    assert offer is not None
    assert offer.board is None and offer.moves is None


@pytest.mark.parametrize(
    ("mode", "name"),
    [
        (None, "game that is not recorded"),
        (DRILLS[Rule.SUBSET].mode, "Subset drill game"),
        (Mode(ModeKind.CUSTOM, "Spiral"), "game of the custom board Spiral"),
        (RUNGS[3].mode, f"ladder game ({RUNGS[3].label})"),
    ],
)
def test_every_kind_of_game_is_described(
    tmp_path: Path, mode: Mode | None, name: str
) -> None:
    path = written(tmp_path, started(), mode=None if mode is None else mode.key)
    offer = read_autosave(path)
    assert offer is not None
    assert offer.mode == mode
    assert offer.level is None
    assert offer.describe().startswith(f"An unfinished {name}: 42 seconds")
    expected = (
        DRILLS[Rule.SUBSET]
        if mode is not None and mode.kind is ModeKind.DRILL
        else None
    )
    assert offer.drill is expected


def test_one_second_and_one_cell_are_singular(tmp_path: Path) -> None:
    path = written(tmp_path, started(), save_elapsed=1.5, save_revealed=[40])
    offer = read_autosave(path)
    assert offer is not None
    assert offer.describe() == "An unfinished Beginner game: 1 second, 1 cell open."


def test_discarding(tmp_path: Path) -> None:
    path = written(tmp_path, started())
    discard_autosave(path)
    assert not path.exists()
    discard_autosave(path)  # already gone
    stuck = tmp_path / "stuck"
    (stuck / "inside").mkdir(parents=True)
    discard_autosave(stuck)  # a directory cannot be unlinked: left alone
    assert stuck.exists()
