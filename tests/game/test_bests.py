"""Personal bests: splits, progress curves, the book and the ghost."""

from __future__ import annotations

from dataclasses import replace

from game import (
    AssistKind,
    BestBook,
    BoardRecord,
    GameRecord,
    Mode,
    ModeKind,
    Move,
    MoveKind,
    Outcome,
    PersonalBest,
    describe_comparison,
    ghost_state,
    progress_curve,
    split_times,
)
from game.bests import ProgressCurve, safe_cells
from generator import Level

BEGINNER = Mode.of_level(Level.BEGINNER)
BOARD = BoardRecord(3, 3, (0, 2), 7)  # seven safe cells


def moves(*times: float) -> tuple[Move, ...]:
    return (
        Move(MoveKind.REVEAL, 7, (7,), (3, 4, 5), None, times[0]),
        Move(MoveKind.FLAG, 0, (0,), (), None, times[0] + 1),
        Move(MoveKind.CHORD, 4, (1,), (1, 6), None, times[1]),
        Move(MoveKind.REVEAL, 8, (8,), (8, 1), None, times[2]),
    )


def make(
    seconds: float = 10.0,
    *,
    times: tuple[float, float, float] = (0.0, 2.0, 5.0),
    outcome: Outcome = Outcome.WON,
    mode: Mode = BEGINNER,
    assists: tuple[AssistKind, ...] = (),
    full: bool = True,
) -> GameRecord:
    level = Level(mode.name) if mode.kind is ModeKind.LEVEL else None
    return GameRecord.new(
        mode=mode,
        level=level,
        outcome=outcome,
        seconds=seconds,
        assists=assists,
        ended=1000.0,
        board=BOARD if full else None,
        moves=moves(*times) if full else None,
    )


def test_the_curve_is_a_step_function_of_the_game_clock() -> None:
    curve = progress_curve(make())
    assert curve is not None
    # Flags open nothing and make no step.
    assert curve.times == (0.0, 2.0, 5.0)
    assert curve.fractions == (3 / 7, 5 / 7, 1.0)
    assert curve.fraction_at(-1.0) == 0.0
    assert curve.fraction_at(0.0) == 3 / 7
    assert curve.fraction_at(4.99) == 5 / 7
    assert curve.fraction_at(99.0) == 1.0
    assert curve.time_to_reach(0.0) == 0.0
    assert curve.time_to_reach(0.6) == 2.0
    assert curve.time_to_reach(1.0) == 5.0
    assert ProgressCurve((0.0,), (0.5,)).time_to_reach(1.0) is None


def test_splits_are_the_first_times_a_share_was_reached() -> None:
    assert split_times(progress_curve(make())) == (0.0, 2.0, 5.0)
    assert split_times(None) == (None, None, None)
    short = ProgressCurve((1.0, 2.0), (0.3, 0.6))
    assert split_times(short) == (1.0, 2.0, None)


def test_records_without_moves_have_no_curve() -> None:
    pruned = make(full=False)
    assert safe_cells(pruned) is None
    assert progress_curve(pruned) is None
    best = PersonalBest.of(pruned)
    assert best.curve is None
    assert best.splits == (None, None, None)
    assert safe_cells(make()) == 7


def test_an_undone_move_takes_its_cells_off_the_curve() -> None:
    boom = Move(MoveKind.REVEAL, 0, (0,), (3, 4), 0, 3.0)
    undo = Move(MoveKind.UNDO, 0, (0,), (), None, 4.0)
    again = Move(MoveKind.REVEAL, 8, (8,), (8, 1, 6, 5), None, 6.0)
    record = replace(make(), moves=(moves(0, 1, 2)[0], boom, undo, again))
    curve = progress_curve(record)
    assert curve is not None
    assert curve.fractions == (3 / 7, 5 / 7, 3 / 7, 1.0)
    # A board with no safe cell has no curve.
    nothing = replace(make(), board=BoardRecord(1, 1, (0,), 0))
    assert progress_curve(nothing) is None


def test_the_book_reads_the_history_once_and_keeps_the_fastest_win() -> None:
    reads = 0
    slow, fast, tie = make(20.0), make(8.0), make(8.0)
    records = [
        slow,
        fast,
        tie,
        make(1.0, assists=(AssistKind.LOADED,)),
        make(1.0, outcome=Outcome.LOST),
        make(5.0, mode=Mode(ModeKind.DRILL, "x")),
    ]

    def load() -> list[GameRecord]:
        nonlocal reads
        reads += 1
        return records

    book = BestBook(load)
    best = book.get(BEGINNER.key)
    assert best is not None
    assert (best.record_id, best.seconds) == (fast.id, 8.0)
    assert book.get(Mode.of_level(Level.EXPERT).key) is None
    assert set(book.bests()) == {BEGINNER.key, "drill:x"}
    assert reads == 1


def test_adding_a_record_compares_it_with_the_best() -> None:
    old = make(10.0, times=(1.0, 4.0, 8.0))
    book = BestBook(lambda: [old])
    slower = make(12.0)
    result = book.add(slower)
    assert result is not None
    assert (result.new_best, result.previous) == (False, book.get(BEGINNER.key))
    assert result.best.record_id == old.id

    faster = make(9.0)
    # The history already holds it by the time the book reads it.
    result = BestBook(lambda: [old, faster]).add(faster)
    assert result is not None and result.new_best
    assert result.previous is not None and result.previous.record_id == old.id

    result = book.add(faster)
    assert result is not None and result.new_best
    assert book.get(BEGINNER.key) == result.best
    assert book.add(make(outcome=Outcome.LOST)) is None
    assert book.add(make(assists=(AssistKind.LOADED,))) is None
    # A mode with no best yet.
    first = BestBook(list).add(make())
    assert first is not None and first.new_best and first.previous is None


def test_notices() -> None:
    old = make(10.0, times=(1.0, 4.0, 8.0))
    book = BestBook(lambda: [old])
    new = book.add(make(9.0))
    assert new is not None
    assert describe_comparison(new) == (
        "New best time! 9.0 s (25% 0.0 s -1.0, 50% 2.0 s -2.0, 75% 5.0 s -3.0)"
    )
    miss = book.add(make(12.5))
    assert miss is not None
    assert describe_comparison(miss) == "12.5 s: +3.5 s on your best"
    first = BestBook(list).add(make(9.0))
    assert first is not None
    assert describe_comparison(first).endswith("(25% 0.0 s, 50% 2.0 s, 75% 5.0 s)")
    # Splits missing on either side are left out or shown plainly.
    bare = BestBook(list).add(make(9.0, full=False))
    assert bare is not None
    assert describe_comparison(bare) == "New best time! 9.0 s"
    pruned_old = BestBook(lambda: [make(10.0, full=False)]).add(make(9.0))
    assert pruned_old is not None
    assert "-" not in describe_comparison(pruned_old).split("(")[1]


def test_the_ghost_races_the_best_curve() -> None:
    best = PersonalBest.of(make())  # 3/7 at 0 s, 5/7 at 2 s, all at 5 s
    ahead = ghost_state(best, 5, 7, 1.0)
    assert ahead is not None
    assert (ahead.mine, ahead.ghost) == (5 / 7, 3 / 7)
    assert ahead.text == "You 71%  Ghost 43%  1.0 s ahead"
    behind = ghost_state(best, 3, 7, 3.0)
    assert behind is not None
    assert behind.text == "You 43%  Ghost 71%  3.0 s behind"
    level = ghost_state(best, 5, 7, 2.0)
    assert level is not None and level.text.endswith("level")
    assert ghost_state(best, 9, 7, 2.0) is not None  # clamped to all of it
    assert ghost_state(replace(best, curve=None), 3, 7, 1.0) is None
    assert ghost_state(best, 3, 0, 1.0) is None
    short = replace(best, curve=ProgressCurve((0.0,), (0.5,)))
    unreached = ghost_state(short, 6, 7, 1.0)
    assert unreached is not None
    assert unreached.text == "You 86%  Ghost 50%"


def test_safe_marks_make_no_step_in_the_curve() -> None:
    plain = make()
    assert plain.moves is not None
    marked = replace(
        plain,
        moves=(Move(MoveKind.MARK, 2, (2,), (), None, 1.0), *plain.moves),
    )
    assert progress_curve(marked) == progress_curve(plain)
