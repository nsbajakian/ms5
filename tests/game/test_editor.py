from __future__ import annotations

from pathlib import Path

import pytest

from game.custom import BoardLibrary, CustomBoard
from game.editor import (
    CHECKING,
    CHOOSE_FIRST,
    FIRST_NOT_MINE,
    MINE_NOT_FIRST,
    NEEDS_GUESS,
    BoardEditor,
)
from tests.game.test_custom import SIMPLE, STUCK
from tests.game.test_session import StepExecutor


def editing(tmp_path: Path) -> tuple[BoardEditor, StepExecutor]:
    executor = StepExecutor()
    library = BoardLibrary(tmp_path / "boards.json")
    return BoardEditor(library, executor=executor, width=5, height=5), executor


def checked(editor: BoardEditor, executor: StepExecutor) -> None:
    executor.run()
    assert editor.poll()


def draw_simple(editor: BoardEditor) -> None:
    for cell in SIMPLE.mines:
        assert editor.toggle_mine(cell)
    assert editor.set_first_click(SIMPLE.first_click)


def test_an_editor_starts_empty_at_nine_by_nine(tmp_path: Path) -> None:
    editor = BoardEditor(BoardLibrary(tmp_path / "boards.json"))
    assert (editor.width, editor.height) == (9, 9)
    assert editor.layout() is None and not editor.checking
    assert editor.text() == f"9 by 9, 0 mines. {CHOOSE_FIRST}"
    assert not editor.poll()
    editor.close()


def test_each_change_is_checked_again(tmp_path: Path) -> None:
    editor, executor = editing(tmp_path)
    assert editor.toggle_mine(4)
    assert not editor.checking  # no first click yet
    assert editor.text() == f"5 by 5, 1 mine. {CHOOSE_FIRST}"
    assert editor.toggle_mine(20)
    assert editor.set_first_click(12)
    assert editor.checking and editor.text().endswith(CHECKING)
    assert not editor.poll()  # still running
    checked(editor, executor)
    assert not editor.checking
    verdict = editor.verdict
    assert verdict is not None and verdict.no_guess
    assert verdict.board.renamed("Simple") == SIMPLE
    assert editor.text() == f"5 by 5, 2 mines. {verdict.describe()}"


def test_a_verdict_for_an_old_layout_is_dropped(tmp_path: Path) -> None:
    editor, executor = editing(tmp_path)
    draw_simple(editor)
    old = executor.queue[-1][0]
    assert editor.toggle_mine(0)
    assert old.cancelled()
    checked(editor, executor)
    verdict = editor.verdict
    assert verdict is not None and 0 in verdict.board.mines


def test_the_first_click_and_mines_exclude_each_other(tmp_path: Path) -> None:
    editor, _ = editing(tmp_path)
    assert editor.set_first_click(3)
    assert not editor.toggle_mine(3)
    assert editor.message == MINE_NOT_FIRST
    assert editor.text().endswith(MINE_NOT_FIRST)
    assert editor.toggle_mine(4)
    assert editor.message == ""  # a change clears it
    assert not editor.set_first_click(4)
    assert editor.message == FIRST_NOT_MINE
    assert editor.toggle_mine(4)  # taken away again
    assert 4 not in editor.mines


def test_resizing_keeps_what_still_fits(tmp_path: Path) -> None:
    editor, _ = editing(tmp_path)
    editor.toggle_mine(editor.grid.cell(4, 4))
    editor.toggle_mine(editor.grid.cell(1, 1))
    editor.set_first_click(editor.grid.cell(3, 0))
    assert editor.resize(4, 6)
    assert editor.mines == {editor.grid.cell(1, 1)}
    assert editor.first_click == editor.grid.cell(3, 0)
    assert editor.resize(2, 2)
    assert editor.first_click is None
    assert not editor.resize(1, 5)
    assert editor.message == "A side has 2 to 50 cells."
    assert not editor.resize(5, 51)
    assert (editor.width, editor.height) == (2, 2)


def test_clearing_removes_everything(tmp_path: Path) -> None:
    editor, _ = editing(tmp_path)
    draw_simple(editor)
    editor.clear()
    assert editor.mines == set() and editor.first_click is None
    assert not editor.checking


def test_the_picture_shows_the_layout_and_where_the_solver_stops(
    tmp_path: Path,
) -> None:
    editor, executor = editing(tmp_path)
    draw_simple(editor)
    picture = editor.picture()
    assert picture.start == 12 and picture.finished
    assert set(picture.revealed) == set(range(25)) - SIMPLE.mines
    assert picture.revealed[3] == 1 and picture.board.mines == SIMPLE.mines
    assert not picture.shaded and not picture.stuck
    checked(editor, executor)
    assert not editor.picture().stuck  # no-guess
    editor.clear()
    for cell in STUCK.mines:
        editor.toggle_mine(cell)
    editor.set_first_click(STUCK.first_click)
    checked(editor, executor)
    verdict = editor.verdict
    assert verdict is not None
    picture = editor.picture()
    assert picture.stuck == verdict.stuck
    assert picture.shaded == set(picture.revealed) - verdict.opened
    assert picture.shaded


def test_saving_opening_and_deleting(tmp_path: Path) -> None:
    editor, executor = editing(tmp_path)
    assert editor.save("Simple") is None
    assert editor.message == CHOOSE_FIRST
    draw_simple(editor)
    assert editor.save("") is None
    assert editor.message == "Give the board a name."
    assert not editor.replaces("Simple")
    saved = editor.save("  Simple ")
    assert saved == SIMPLE
    assert editor.name == "Simple" and editor.message == "Saved Simple."
    assert editor.library.get("Simple") == SIMPLE
    assert not editor.replaces("Simple")  # the same layout
    editor.toggle_mine(0)
    assert editor.replaces(" Simple")
    assert not editor.replaces("Other")
    editor.clear()
    assert not editor.replaces("Simple")  # nothing to save
    assert not editor.open("Missing")
    assert editor.message == "There is no saved board named Missing."
    editor.resize(9, 9)
    assert editor.open("Simple")
    assert editor.message == "Opened Simple."
    assert (editor.width, editor.height) == (5, 5)
    assert editor.mines == SIMPLE.mines and editor.first_click == 12
    checked(editor, executor)
    assert editor.delete("Simple")
    assert editor.message == "Deleted Simple."
    assert not editor.delete("Simple")
    assert editor.message == "There is no board Simple."


def test_library_write_failures_are_told(tmp_path: Path) -> None:
    editor, _ = editing(tmp_path)
    draw_simple(editor)
    assert editor.save("Simple") is not None
    blocker = tmp_path / "file"
    blocker.write_text("", encoding="utf-8")
    editor.library.path = blocker / "boards.json"
    assert editor.save("Other") is None
    assert editor.message.startswith("Could not save the board: ")
    assert not editor.delete("Simple")
    assert editor.message.startswith("Could not delete the board: ")


def test_only_a_checked_no_guess_board_can_be_played(tmp_path: Path) -> None:
    editor, executor = editing(tmp_path)
    assert editor.playable("Simple") is None
    assert editor.message == CHOOSE_FIRST
    draw_simple(editor)
    assert editor.playable("Simple") is None
    assert editor.message == CHECKING
    checked(editor, executor)
    assert editor.playable(" ") is None
    assert editor.message == "Give the board a name."
    verified = editor.playable("Simple")
    assert verified is not None
    assert verified.board == SIMPLE
    assert editor.library.get("Simple") == SIMPLE
    editor.clear()
    for cell in STUCK.mines:
        editor.toggle_mine(cell)
    editor.set_first_click(STUCK.first_click)
    checked(editor, executor)
    assert editor.playable("Stuck") is None
    assert editor.message == NEEDS_GUESS


@pytest.mark.parametrize("board", [SIMPLE, STUCK])
def test_the_checked_board_matches_the_layout(
    tmp_path: Path, board: CustomBoard
) -> None:
    editor, executor = editing(tmp_path)
    editor.library.put(board)
    assert editor.open(board.name)
    checked(editor, executor)
    verdict = editor.verdict
    assert verdict is not None
    assert verdict.board.renamed(board.name) == board


def test_closing_stops_the_checks(tmp_path: Path) -> None:
    editor, executor = editing(tmp_path)
    editor.close()
    assert executor.shut_down
