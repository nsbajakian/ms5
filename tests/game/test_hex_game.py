"""Level games on hex boards, in their own mode."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from game import GameRecord, Mode, ModeKind, Outcome
from game.autosave import read_autosave
from game.codes import request_code
from game.game import Game
from game.history import BoardRecord
from game.levels import level_for
from game.mode_records import RecordBook
from game.positions import Position
from game.save import SaveError, dumps, loads
from game.session import RESUMED
from game.skills import mode_label
from generator import HEX_PRESETS, PRESETS, GenerationRequest, Generator, Level
from tests.game.test_pause_autosave import autosaving
from tests.game.test_session import Harness

HEX = Mode.of_hex(Level.BEGINNER)


def started_hex_game() -> Game:
    game = Game.for_preset(HEX_PRESETS[Level.BEGINNER], seed=4, generator=Generator())
    assert game.grid.hex
    game.reveal(40, 1.0)
    return game


def test_modes_name_their_level() -> None:
    assert HEX.key == "hex:beginner" and HEX.level is Level.BEGINNER
    assert Mode.without_chords(Level.EXPERT).level is Level.EXPERT
    assert Mode(ModeKind.CUSTOM, "Spiral").level is None


def test_level_for_matches_the_shape() -> None:
    for level in Level:
        for presets, hex_board in ((PRESETS, False), (HEX_PRESETS, True)):
            p = presets[level]
            request = GenerationRequest(
                p.width, p.height, p.mines, 0, p.difficulty, hex=hex_board
            )
            assert level_for(request) is level
    p = PRESETS[Level.BEGINNER]
    square_on_hex = GenerationRequest(
        p.width, p.height, p.mines, 0, PRESETS[Level.EXPERT].difficulty, hex=True
    )
    assert level_for(square_on_hex) is None


def test_a_hex_save_round_trips() -> None:
    game = started_hex_game()
    text = dumps(game, 2.0)
    assert json.loads(text)["request"]["hex"] is True
    loaded = loads(text, 3.0)
    assert loaded.grid.hex and loaded.board == game.board


def test_a_square_save_has_no_hex_field() -> None:
    game = Game.for_level(Level.BEGINNER, seed=4, generator=Generator())
    game.reveal(40, 1.0)
    assert "hex" not in json.loads(dumps(game, 2.0))["request"]


def test_a_malformed_hex_field_is_refused() -> None:
    data = json.loads(dumps(started_hex_game(), 2.0))
    data["request"]["hex"] = "yes"
    with pytest.raises(SaveError, match="hex must be true or false"):
        loads(json.dumps(data), 3.0)


def _record(hex_board: bool) -> GameRecord:
    return GameRecord.new(
        mode=HEX if hex_board else Mode.of_level(Level.BEGINNER),
        level=None if hex_board else Level.BEGINNER,
        outcome=Outcome.WON,
        seconds=10.0,
        assists=(),
        ended=100.0,
        board=BoardRecord(9, 9, (0, 1), 40, hex_board),
        moves=(),
    )


def test_records_keep_the_board_shape() -> None:
    record = _record(True)
    data = record.to_json()
    assert data["board"]["hex"] is True
    assert GameRecord.from_json(data).board == record.board
    assert record.board is not None and record.board.grid.hex
    assert "hex" not in _record(False).to_json()["board"]
    data["board"]["hex"] = 1
    with pytest.raises(ValueError, match="hex"):
        GameRecord.from_json(data)


def test_positions_keep_the_board_shape() -> None:
    game = started_hex_game()
    assert game.board is not None
    position = Position(game.board, frozenset(game.revealed))
    data = position.to_json()
    assert data["hex"] is True
    assert Position.from_json(data) == position
    data["hex"] = "no"
    with pytest.raises(ValueError, match="hex"):
        Position.from_json(data)


def test_hex_modes_are_named_and_listed_after_the_square_ones() -> None:
    hex_record = _record(True)
    assert mode_label(hex_record) == "Beginner, hex"
    book = RecordBook(list)
    book.add(hex_record)
    book.add(_record(False))
    assert [row[0] for row in book.rows()] == ["Beginner", "Beginner, hex"]


def test_hex_starts_a_level_game_on_hexagons(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    session = h.session
    assert session.set_no_chord(True)
    assert session.set_hex(True)
    assert session.hex and not session.no_chord and session.chording
    assert session.course == "Beginner, hex"
    assert session.stats.mode == HEX and session.stats.level is None
    assert session.game.grid.hex
    h.win()
    h.session.update()
    (record,) = session.stats.history.records()
    assert record.mode == HEX and record.board is not None and record.board.hex
    assert session.stats.stats.level(Level.BEGINNER).played == 0
    assert session.new_game()
    assert session.game.grid.hex
    assert session.set_no_chord(True)
    assert not session.hex and not session.game.grid.hex
    assert session.set_hex(False) and session.no_chord


def test_switching_to_hex_is_refused_while_busy(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert h.session.open_cell(0)
    assert not h.session.set_hex(True)
    assert not h.session.hex


def test_a_loaded_or_coded_game_sets_the_shape(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert h.session.set_hex(True)
    h.first_click()
    path = tmp_path / "game.ms5.json"
    assert h.session.save(path)
    generated = h.session.game.generated
    assert generated is not None
    assert h.session.set_hex(False)
    assert h.session.load(path)
    h.executor.run()
    assert h.session.poll()
    assert h.session.hex and h.session.stats.mode == HEX and h.session.stats.assisted
    assert h.session.set_hex(False)
    assert h.session.open_code(request_code(generated.request))
    assert h.session.hex and h.session.game.grid.hex
    assert h.session.stats.mode == HEX


def test_a_hex_game_resumes_on_hexagons(tmp_path: Path) -> None:
    old, path = autosaving(tmp_path)
    assert old.session.set_hex(True)
    old.first_click()
    old.session.close()
    offer = read_autosave(path)
    assert offer is not None and offer.hex and offer.mode == HEX
    assert offer.level is Level.BEGINNER
    assert offer.describe().startswith("An unfinished Beginner game on a hex board")
    assert offer.board is not None and offer.board.hex
    h, _ = autosaving(tmp_path)
    assert h.session.saved_game() == offer
    assert h.session.resume_saved()
    h.executor.run()
    assert h.session.poll()
    assert h.said[-1] == RESUMED
    assert h.session.hex and h.session.game.grid.hex
    assert h.session.stats.mode == HEX and not h.session.stats.assisted
