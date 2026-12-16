from __future__ import annotations

from fractions import Fraction

from board import Board, Grid
from game import (
    Game,
    Move,
    MoveAnalysis,
    MoveKind,
    ReplayAnalyzer,
    ReplayBoard,
    Verdict,
    narrate,
    narrate_summary,
    summarize,
)
from solver import ProbabilityEngine
from tests.fixtures import COIN, COIN_CLICK, ONE_TWO_ONE, ONE_TWO_ONE_CLICK
from tests.game.test_game import fixed


def play(board: Board, click: int, *cells: int) -> Game:
    game = Game(
        board.grid.width,
        board.grid.height,
        board.mine_count,
        lambda _click: fixed(board, click),
    )
    game.reveal(click, 1.0)
    for cell in cells:
        game.reveal(cell, 2.0)
    return game


def analyses(game: Game) -> list[MoveAnalysis]:
    assert game.board is not None
    return list(ReplayAnalyzer(game.board, game.moves).analyze_all())


def test_first_click_is_the_opening() -> None:
    first = analyses(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK))[0]
    assert first.verdict is Verdict.OPENING
    assert first.risk is None
    assert first.odds is None
    assert first.suggestion is None


def test_a_deducible_move_is_forced() -> None:
    result = analyses(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1))
    forced = result[1]
    assert forced.verdict is Verdict.FORCED
    assert forced.risk == 0
    assert forced.odds is not None
    assert forced.suggestion is None


def test_a_coin_flip_is_a_guess_without_a_safe_alternative() -> None:
    result = analyses(play(COIN, COIN_CLICK, 0))
    guess = result[1]
    assert guess.verdict is Verdict.GUESS
    assert guess.risk == Fraction(1, 3)
    assert guess.suggestion is None
    assert guess.move.exploded == 0
    summary = summarize(result)
    assert (summary.moves, summary.forced, summary.guesses) == (2, 0, 1)
    assert summary.missed == 0
    assert summary.survival == Fraction(2, 3)
    assert summary.fatal == 1


def test_a_missed_deduction_gets_a_suggestion() -> None:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 0)
    guess = analyses(game)[1]
    assert guess.verdict is Verdict.GUESS
    assert guess.risk == 1
    assert guess.suggestion is not None
    assert guess.suggestion.cell == 1
    assert guess.suggestion.explanation.safe == {1}
    assert summarize(analyses(game)).survival == 0


def test_suggestion_is_the_safe_cell_nearest_the_move() -> None:
    # Clicking 3 opens 2 and 4; the mines at 1 and 5 are then certain and
    # the global mine count proves both ends (0 and 6) safe in one step.
    strip = Board(Grid(7, 1), frozenset({1, 5}))
    near_left = analyses(play(strip, 3, 1))[1].suggestion
    near_right = analyses(play(strip, 3, 5))[1].suggestion
    assert near_left is not None
    assert near_right is not None
    assert (near_left.cell, near_right.cell) == (0, 6)
    assert near_left.step.safe == near_right.step.safe == {0, 6}


def test_oversized_regions_fall_back_to_the_solver() -> None:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    assert game.board is not None
    engine = ProbabilityEngine(region_cap=1)
    forced = list(ReplayAnalyzer(game.board, game.moves, engine).analyze_all())[1]
    assert forced.verdict is Verdict.FORCED
    assert forced.risk is None
    lost = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 0)
    unknown = list(ReplayAnalyzer(game.board, lost.moves, engine).analyze_all())[1]
    assert unknown.verdict is Verdict.UNKNOWN
    assert unknown.suggestion is None
    assert summarize([unknown]).unknown == 1


def test_analysis_can_be_cancelled() -> None:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    assert game.board is not None
    analyzer = ReplayAnalyzer(game.board, game.moves)
    assert list(analyzer.analyze_all(lambda: True)) == []
    seen: list[MoveAnalysis] = []
    for item in analyzer.analyze_all(lambda: bool(seen)):
        seen.append(item)
    assert len(seen) == 1


def test_narration_covers_each_verdict() -> None:
    grid = ONE_TWO_ONE.grid
    opening = analyses(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1))
    assert "first click is always safe" in narrate(opening[0], grid)
    assert "Provably safe" in narrate(opening[1], grid)

    missed = analyses(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 0))[1]
    text = narrate(missed, grid)
    assert "A guess: 100% chance of a mine. It was a mine." in text
    assert "You should have played (2, 1)" in text

    coin = analyses(play(COIN, COIN_CLICK, 0))[1]
    assert "No provably safe move was found." in narrate(coin, COIN.grid)

    unknown = MoveAnalysis(1, Move(MoveKind.REVEAL, 0, (0,), (), 0), Verdict.UNKNOWN)
    assert "too large to judge" in narrate(unknown, grid)
    assert "It was a mine." in narrate(unknown, grid)


def test_narration_names_the_kind_of_move() -> None:
    grid = ONE_TWO_ONE.grid
    chord = MoveAnalysis(0, Move(MoveKind.CHORD, 3, (1,), (1,)), Verdict.OPENING)
    auto = MoveAnalysis(0, Move(MoveKind.AUTO, 1, (1,), (1,)), Verdict.OPENING)
    assert "chorded (1, 2)" in narrate(chord, grid)
    assert "auto step" in narrate(auto, grid)


def test_summary_text() -> None:
    result = analyses(play(COIN, COIN_CLICK, 0))
    text = narrate_summary(summarize(result))
    assert "2 moves: 0 provably safe, 1 guesses (0 with a safe alternative)." in text
    assert "67%" in text
    assert "ended on move 2" in text
    safe = analyses(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1))
    quiet = narrate_summary(summarize(safe))
    assert "ended" not in quiet
    assert "not judged" not in quiet
    unknown = MoveAnalysis(0, Move(MoveKind.REVEAL, 0, (0,), (), None), Verdict.UNKNOWN)
    assert "1 not judged" in narrate_summary(summarize([unknown]))


def test_replay_board_walks_through_the_game() -> None:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 0)
    assert game.board is not None
    board = ReplayBoard(game.board, game.moves)
    assert board.length == 2
    assert board.moves == game.moves
    assert board.grid == ONE_TWO_ONE.grid
    assert board.board is game.board
    assert board.flags == frozenset()
    assert dict(board.revealed) == {}
    assert not board.finished

    board.show(1)
    assert set(board.revealed) == {3, 4, 5, 6, 7, 8}
    assert board.exploded is None
    assert not board.finished

    board.show(99)
    assert board.position == 2
    assert board.finished
    assert board.exploded == 0

    board.show(-4)
    assert board.position == 0
    assert dict(board.revealed) == {}


def test_replay_board_of_a_won_game_has_no_explosion() -> None:
    game = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    assert game.board is not None
    board = ReplayBoard(game.board, game.moves)
    board.show(board.length)
    assert board.finished
    assert board.exploded is None


def test_replay_board_without_moves() -> None:
    board = ReplayBoard(ONE_TWO_ONE, ())
    assert board.finished
    assert board.exploded is None
