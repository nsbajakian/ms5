from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

import pytest

from board import Board, Grid
from game import (
    Game,
    Move,
    MoveAnalysis,
    MoveKind,
    ReplayAnalyzer,
    ReplayBoard,
    Verdict,
    describe_clicks,
    narrate,
    narrate_summary,
    summarize,
)
from solver import KnowledgeState, Oracle, ProbabilityEngine, Solver, SolveResult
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


def test_analysis_can_be_canceled() -> None:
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


def flagged(board: Board, click: int, *actions: tuple[str, int]) -> Game:
    """Play a click, then flags (``"flag"``) and reveals (``"open"``)."""
    game = play(board, click)
    for action, cell in actions:
        if action == "flag":
            game.toggle_flag(cell, 0.0)
        else:
            game.reveal(cell, 2.0)
    return game


def test_flagging_a_provable_mine_is_forced() -> None:
    result = analyses(flagged(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, ("flag", 0)))
    item = result[1]
    assert (item.verdict, item.risk, item.wrong_flags) == (Verdict.FORCED, 0, ())
    assert narrate(item, ONE_TWO_ONE.grid).endswith("Provably a mine.")


def test_flagging_a_provably_safe_cell_is_a_bad_assumption() -> None:
    item = analyses(flagged(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, ("flag", 1)))[1]
    assert (item.verdict, item.risk, item.wrong_flags) == (Verdict.GUESS, 1, (1,))
    assert item.suggestion is None
    text = narrate(item, ONE_TWO_ONE.grid)
    assert "flagged (2, 1)" in text
    assert "A bad assumption: this cell was provably safe. The flag was wrong." in text


def test_an_unprovable_flag_is_an_assumption() -> None:
    right, wrong = (
        analyses(flagged(COIN, COIN_CLICK, ("flag", cell)))[1] for cell in (0, 1)
    )
    assert (right.verdict, right.risk, right.wrong_flags) == (
        Verdict.GUESS,
        Fraction(2, 3),
        (),
    )
    assert wrong.wrong_flags == (1,)
    assert (
        "An assumption: not provable, 33% chance of a mine. The flag was right."
        in narrate(right, COIN.grid)
    )
    assert "The flag was wrong." in narrate(wrong, COIN.grid)


def test_removing_a_flag_is_not_judged() -> None:
    game = flagged(COIN, COIN_CLICK, ("flag", 1), ("flag", 1))
    item = analyses(game)[2]
    assert item.verdict is Verdict.RETRACTED
    assert narrate(item, COIN.grid) == "Move 3: removed the flag on (2, 1)."


def test_a_flag_before_the_first_click_is_judged_on_the_mine_density() -> None:
    game = Game(2, 2, 1, lambda _click: fixed(COIN, COIN_CLICK))
    game.toggle_flag(0, 0.0)
    game.reveal(COIN_CLICK, 1.0)
    first = analyses(game)[0]
    assert (first.verdict, first.risk) == (Verdict.GUESS, Fraction(3, 4))
    assert analyses(game)[1].verdict is Verdict.OPENING


def test_flags_in_the_fallback_use_the_solver() -> None:
    engine = ProbabilityEngine(region_cap=1)
    mine = flagged(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, ("flag", 0))
    safe = flagged(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, ("flag", 1))
    assert mine.board is not None
    proven = list(ReplayAnalyzer(mine.board, mine.moves, engine).analyze_all())[1]
    unproven = list(ReplayAnalyzer(mine.board, safe.moves, engine).analyze_all())[1]
    assert (proven.verdict, proven.risk) == (Verdict.FORCED, None)
    assert unproven.verdict is Verdict.UNKNOWN
    assert "found no proof that this was a mine. The flag was wrong." in narrate(
        unproven, ONE_TWO_ONE.grid
    )


def test_a_chord_on_a_wrong_flag_is_called_out() -> None:
    game = flagged(COIN, COIN_CLICK, ("flag", 1))
    game.chord(COIN_CLICK, 3.0)  # opens 0 and 2: 0 is a mine
    result = analyses(game)
    chord = result[2]
    assert chord.move.kind is MoveKind.CHORD
    assert chord.wrong_flags == (1,)
    text = narrate(chord, COIN.grid)
    assert "It was a mine." in text
    assert text.endswith("It relied on a wrong flag at (2, 1).")
    summary = summarize(result)
    assert (summary.flags, summary.assumptions, summary.wrong_flags) == (1, 1, 1)
    assert (summary.moves, summary.guesses) == (2, 1)
    assert "Flags: 1 placed, 1 not provable, 1 wrong." in narrate_summary(summary)


def test_a_chord_on_right_flags_has_no_wrong_flags() -> None:
    game = flagged(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, ("flag", 0))
    game.chord(3, 3.0)
    chord = analyses(game)[2]
    assert chord.wrong_flags == ()
    assert "wrong flag" not in narrate(chord, ONE_TWO_ONE.grid)


def test_replay_board_shows_the_players_flags() -> None:
    game = flagged(COIN, COIN_CLICK, ("flag", 1), ("flag", 1), ("flag", 2))
    assert game.board is not None
    board = ReplayBoard(game.board, game.moves)
    seen = []
    for position in range(board.length + 1):
        board.show(position)
        seen.append(board.flags)
    assert seen == [
        frozenset(),
        frozenset(),
        frozenset({1}),
        frozenset(),
        frozenset({2}),
    ]


def test_a_chord_is_as_risky_as_its_worst_cell() -> None:
    moves = [
        Move(MoveKind.REVEAL, ONE_TWO_ONE_CLICK, (7,), (3, 4, 5, 6, 7, 8)),
        Move(MoveKind.CHORD, 4, (0, 1), (), exploded=0),
    ]
    result = list(ReplayAnalyzer(ONE_TWO_ONE, moves).analyze_all())
    assert result[1].risk == 1


@pytest.mark.parametrize(
    ("near", "far"),
    [
        ((3, 1), (0, 3)),
        ((1, 3), (3, 0)),
        ((3, 2), (3, 0)),
        ((4, 3), (0, 3)),
        ((3, 4), (3, 0)),
    ],
)
def test_the_suggestion_is_the_safe_cell_nearest_the_move(
    near: tuple[int, int], far: tuple[int, int]
) -> None:
    grid = Grid(7, 7)
    mine = grid.cell(3, 3)
    proof = analyses(play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 0))[1].suggestion
    assert proof is not None
    step = replace(proof.step, safe=frozenset({grid.cell(*near), grid.cell(*far)}))

    class OneStep(Solver):
        def solve(
            self, state: KnowledgeState, oracle: Oracle | None = None
        ) -> SolveResult:
            return replace(super().solve(state, oracle), steps=(step,))

    moves = [
        Move(MoveKind.REVEAL, 0, (0,), (0,)),
        Move(MoveKind.REVEAL, mine, (mine,), (), exploded=mine),
    ]
    analyzer = ReplayAnalyzer(Board(grid, frozenset({mine})), moves, solver=OneStep())
    suggestion = list(analyzer.analyze_all())[1].suggestion
    assert suggestion is not None
    assert suggestion.cell == grid.cell(*near)


def test_click_summary_compares_with_the_minimum() -> None:
    won = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    assert describe_clicks(ONE_TWO_ONE, won.moves) == (
        "Clicks: 2 against a minimum of 2 (100% efficient)."
    )
    lost = play(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 0)
    assert describe_clicks(ONE_TWO_ONE, lost.moves) == (
        "Clicks: 2; opening every safe cell takes at least 2."
    )
    assert describe_clicks(ONE_TWO_ONE, ()) == ""


def marked(board: Board, click: int, *cells: int) -> Game:
    """Play a click, then toggle a safe mark on each cell given."""
    game = play(board, click)
    for cell in cells:
        game.toggle_mark(cell, 0.0)
    return game


def test_marking_a_provably_safe_cell_is_forced() -> None:
    item = analyses(marked(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1))[1]
    assert (item.verdict, item.risk, item.wrong_marks) == (Verdict.FORCED, 0, ())
    text = narrate(item, ONE_TWO_ONE.grid)
    assert "marked (2, 1) as safe" in text and text.endswith("Provably safe.")


def test_marking_a_provable_mine_is_a_bad_assumption() -> None:
    item = analyses(marked(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 0))[1]
    assert (item.verdict, item.risk, item.wrong_marks) == (Verdict.GUESS, 1, (0,))
    assert item.suggestion is None
    text = narrate(item, ONE_TWO_ONE.grid)
    assert (
        "A bad assumption: this cell was provably a mine. The mark was wrong." in text
    )


def test_an_unprovable_mark_is_an_assumption() -> None:
    right, wrong = (analyses(marked(COIN, COIN_CLICK, cell))[1] for cell in (1, 0))
    assert (right.verdict, right.risk, right.wrong_marks) == (
        Verdict.GUESS,
        Fraction(1, 3),
        (),
    )
    assert wrong.wrong_marks == (0,)
    assert (
        "An assumption: not provable, 33% chance of a mine. The mark was right."
        in narrate(right, COIN.grid)
    )
    assert "The mark was wrong." in narrate(wrong, COIN.grid)


def test_removing_a_mark_is_not_judged() -> None:
    item = analyses(marked(COIN, COIN_CLICK, 1, 1))[2]
    assert item.verdict is Verdict.RETRACTED
    assert narrate(item, COIN.grid) == "Move 3: removed the mark on (2, 1)."


def test_marks_in_the_fallback_use_the_solver() -> None:
    engine = ProbabilityEngine(region_cap=1)
    safe = marked(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 1)
    mine = marked(ONE_TWO_ONE, ONE_TWO_ONE_CLICK, 0)
    assert safe.board is not None
    proven = list(ReplayAnalyzer(safe.board, safe.moves, engine).analyze_all())[1]
    unproven = list(ReplayAnalyzer(safe.board, mine.moves, engine).analyze_all())[1]
    assert (proven.verdict, proven.risk) == (Verdict.FORCED, None)
    assert unproven.verdict is Verdict.UNKNOWN
    assert "found no proof that this was safe. The mark was wrong." in narrate(
        unproven, ONE_TWO_ONE.grid
    )


def test_a_mark_before_the_first_click_is_judged_on_the_mine_density() -> None:
    game = Game(2, 2, 1, lambda _click: fixed(COIN, COIN_CLICK))
    game.toggle_mark(0, 0.0)
    game.reveal(COIN_CLICK, 1.0)
    first = analyses(game)[0]
    assert (first.verdict, first.risk) == (Verdict.GUESS, Fraction(1, 4))


def test_marks_have_their_own_summary_and_no_effect_on_the_move_counts() -> None:
    game = marked(COIN, COIN_CLICK, 0, 1)
    summary = summarize(analyses(game))
    assert (summary.marks, summary.mark_assumptions, summary.wrong_marks) == (2, 2, 1)
    assert (summary.moves, summary.guesses, summary.flags) == (1, 0, 0)
    assert "Safe marks: 2 placed, 2 not provable, 1 wrong." in narrate_summary(summary)


def test_replay_board_shows_the_players_marks() -> None:
    game = marked(COIN, COIN_CLICK, 1, 1, 2)
    assert game.board is not None
    board = ReplayBoard(game.board, game.moves)
    seen = []
    for position in range(board.length + 1):
        board.show(position)
        seen.append(board.marks)
    assert seen == [
        frozenset(),
        frozenset(),
        frozenset({1}),
        frozenset(),
        frozenset({2}),
    ]


def test_notes_are_shown_and_not_judged() -> None:
    game = play(COIN, COIN_CLICK)
    game.cycle_mark(1, 0.0)
    game.cycle_mark(1, 0.0)
    game.cycle_mark(1, 0.0)
    assert game.board is not None
    items = list(ReplayAnalyzer(game.board, game.moves).analyze_all())
    assert [item.verdict for item in items[3:]] == [Verdict.RETRACTED] * 2
    assert narrate(items[3], COIN.grid) == "Move 4: put a note on (2, 1)."
    assert narrate(items[4], COIN.grid) == "Move 5: removed the note on (2, 1)."
    board = ReplayBoard(game.board, game.moves)
    seen = []
    for position in range(board.length + 1):
        board.show(position)
        seen.append(board.notes)
    assert seen == [frozenset()] * 4 + [frozenset({1}), frozenset()]
