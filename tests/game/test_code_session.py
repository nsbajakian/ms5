from __future__ import annotations

from pathlib import Path

import pytest

from game import GameStatus
from game.codes import layout_code, request_code
from game.custom import BoardLibrary, CustomBoard
from game.game import Game
from game.history import Mode, ModeKind
from game.session import NO_BOARD_YET, START_HERE
from game.training import DRILLS
from generator import PRESETS, GenerationRequest, Generator, Level
from tests.game.test_custom import GLOBAL, PAIR
from tests.game.test_session import Harness


def _request(level: Level = Level.BEGINNER, click: int = 40) -> GenerationRequest:
    p = PRESETS[level]
    return GenerationRequest(p.width, p.height, p.mines, click, p.difficulty, seed=77)


def test_a_request_game_starts_only_at_its_first_click() -> None:
    request = _request()
    game = Game.for_request(request)
    assert game.start_cell == 40
    assert game.reveal(0, 1.0) == frozenset()
    assert game.reveal(40, 1.0)
    assert game.start_cell is None
    assert game.generated is not None and game.generated.request == request
    again = Generator().generate(request)
    assert (game.generated.board, game.generated.proof) == (again.board, again.proof)


def test_no_code_before_the_board_exists(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert h.session.board_code() is None
    assert h.said[-1] == NO_BOARD_YET


def test_a_played_board_has_a_code_that_plays_it_again(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    played = h.session.game.generated
    assert played is not None
    code = h.session.board_code()
    assert code == request_code(played.request)
    assert h.session.open_code(code)
    assert h.said[-1] == f"Board code opened. {START_HERE} It counts as assisted."
    game = h.session.game
    assert game.start_cell == played.request.first_click
    assert h.session.stats.level is Level.BEGINNER and h.session.stats.assisted
    assert h.session.open_cell(played.request.first_click)
    h.executor.run()
    assert h.session.poll()
    assert game.generated is not None and game.generated.board == played.board
    h.finish()
    h.session.update()
    *_, record = h.session.stats.history.records()
    assert record.assisted and record.level is Level.BEGINNER


def test_a_level_code_follows_no_chording(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert h.session.set_no_chord(True)
    assert h.session.open_code(request_code(_request(Level.EXPERT, 0)))
    assert h.session.level is Level.EXPERT
    assert h.session.stats.mode == Mode.without_chords(Level.EXPERT)


def test_a_drill_code_is_not_recorded(tmp_path: Path) -> None:
    h = Harness(tmp_path, level=Level.INTERMEDIATE)
    preset = next(iter(DRILLS.values())).preset
    request = GenerationRequest(
        preset.width, preset.height, preset.mines, 0, preset.difficulty, seed=3
    )
    assert h.session.open_code(request_code(request))
    assert h.session.level is Level.INTERMEDIATE
    assert h.session.stats.mode is None and h.session.stats.level is None


def test_a_text_seed_has_no_code(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.first_click()
    game = h.session.game
    assert game.generated is not None
    request = game.generated.request
    game._generated = Generator().generate(
        GenerationRequest(
            request.width,
            request.height,
            request.mines,
            request.first_click,
            request.difficulty,
            seed="text",
        )
    )
    assert h.session.board_code() is None
    assert "seed" in h.said[-1]


def test_a_bad_code_is_refused(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    before = h.session.game
    assert not h.session.open_code("MS5-ZZZZ")
    assert "incomplete" in h.said[-1]
    assert h.session.game is before


def test_a_code_is_refused_while_busy(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert h.session.open_cell(0)
    assert not h.session.open_code(request_code(_request()))


def test_a_layout_code_is_checked_kept_and_played(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    library = BoardLibrary(tmp_path / "boards.json")
    library.put(CustomBoard("Global", 2, 2, frozenset(), 0))
    assert h.session.open_code(layout_code(GLOBAL), library.keep)
    assert h.session.busy
    h.executor.run()
    assert h.session.poll()
    kept = GLOBAL.renamed("Global (2)")
    assert library.get("Global (2)") == kept
    assert h.session.stats.mode == Mode(ModeKind.CUSTOM, "Global (2)")
    game = h.session.game
    assert game.custom is not None and game.custom.board == kept
    assert game.status is GameStatus.READY and game.start_cell == GLOBAL.first_click
    assert h.session.board_code() == layout_code(kept)


def test_a_layout_code_needing_a_guess_is_refused(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    before = h.session.game
    assert h.session.open_code(layout_code(PAIR))
    h.executor.run()
    assert h.session.poll()
    assert h.said[-1] == "This code's board needs a guess, so it cannot be played."
    assert h.session.game is before


@pytest.mark.parametrize("taken", [0, 1, 2])
def test_keep_numbers_names_another_layout_holds(tmp_path: Path, taken: int) -> None:
    library = BoardLibrary(tmp_path / "boards.json")
    other = CustomBoard("A" * 40, 2, 2, frozenset(), 0)
    library.put(other)
    for number in range(2, 2 + taken):
        library.put(other.renamed("A" * 36 + f" ({number})"))
    board = GLOBAL.renamed("A" * 40)
    kept = library.keep(board)
    assert kept.name == "A" * 36 + f" ({2 + taken})"
    assert library.keep(board) == kept
    assert library.keep(kept) == kept


def test_a_layout_code_that_cannot_be_saved_is_not_played(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    before = h.session.game

    def fail(board: CustomBoard) -> CustomBoard:
        raise OSError("read-only")

    assert h.session.open_code(layout_code(GLOBAL), fail)
    h.executor.run()
    assert h.session.poll()
    assert h.said[-1] == "The board could not be saved: read-only"
    assert h.session.game is before
