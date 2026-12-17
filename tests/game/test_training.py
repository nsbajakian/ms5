"""Training: drills, the ladder and the recommended drill."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import MappingProxyType

import pytest

from game import AssistKind, Game, GameRecord, Mode, ModeKind, Outcome, StatsRecorder
from game.skills import RuleResult, SkillReport
from game.training import (
    DRILLS,
    LOSSES_TO_DROP,
    RECENT_GAMES,
    RUNGS,
    Climb,
    Ladder,
    LadderState,
    recommended,
    rung_of,
)
from generator import PRESETS, GenerationRequest, Generator, Level
from solver import Rule
from tests.game.test_records import make
from tests.game.test_stats import won_game

TOP = len(RUNGS) - 1


def rung(
    number: int,
    outcome: Outcome = Outcome.WON,
    assists: tuple[AssistKind, ...] = (),
) -> GameRecord:
    mode = Mode(ModeKind.RUNG, str(number))
    return make(mode=mode, outcome=outcome, assists=assists)


@pytest.mark.parametrize("rule", list(Rule))
def test_every_drill_board_needs_its_rule(rule: Rule) -> None:
    drill = DRILLS[rule]
    preset = drill.preset
    assert drill.mode == Mode(ModeKind.DRILL, rule.value)
    assert drill.label == f"{rule.value} drill"
    request = GenerationRequest(
        preset.width, preset.height, preset.mines, 0, preset.difficulty, seed=3
    )
    board = Generator().generate(request)
    steps = [step.rule for step in board.proof.steps]
    assert steps.count(rule) >= max(preset.difficulty.min_focus_steps, 1)


def test_the_ladder_runs_from_beginner_to_master_through_the_presets() -> None:
    assert [r.number for r in RUNGS] == list(range(1, 10))
    levels = [r.level for r in RUNGS if r.level is not None]
    assert levels == list(Level)
    for r in RUNGS:
        if r.level is not None:
            assert r.preset == PRESETS[r.level]
    assert RUNGS[3].label == "Rung 4 of 9 (Intermediate)"
    assert RUNGS[1].label == "Rung 2 of 9"
    assert RUNGS[1].mode == Mode(ModeKind.RUNG, "2")
    tiers = [r.preset.difficulty.max_tier for r in RUNGS]
    assert tiers == sorted(tiers)


@pytest.mark.parametrize(
    ("mode", "index"),
    [
        (Mode(ModeKind.RUNG, "1"), 0),
        (Mode(ModeKind.RUNG, "9"), 8),
        (Mode(ModeKind.RUNG, "10"), None),
        (Mode(ModeKind.RUNG, "0"), None),
        (Mode(ModeKind.RUNG, "x"), None),
        (Mode(ModeKind.DRILL, "1"), None),
        (Mode.of_level(Level.BEGINNER), None),
    ],
)
def test_rung_of(mode: Mode, index: int | None) -> None:
    assert rung_of(mode) == index


def test_a_win_moves_up_and_stops_at_the_top() -> None:
    assert LadderState(2, 1).after(rung(3)) == LadderState(3)
    assert LadderState(TOP).after(rung(TOP + 1)) == LadderState(TOP)


def test_two_losses_in_a_row_move_down_and_stop_at_the_bottom() -> None:
    state = LadderState(4).after(rung(5, Outcome.LOST))
    assert state == LadderState(4, 1)
    assert state.after(rung(5, Outcome.ABANDONED)) == LadderState(3)
    assert LOSSES_TO_DROP == 2
    assert LadderState(0, 1).after(rung(1, Outcome.LOST)) == LadderState(0)


def test_a_win_clears_the_losses() -> None:
    state = LadderState(4, 1).after(rung(5)).after(rung(6, Outcome.LOST))
    assert state == LadderState(5, 1)


def test_assisted_wins_change_nothing_and_assisted_losses_count() -> None:
    hinted = (AssistKind.HINT_CELL,)
    assert LadderState(4, 1).after(rung(5, assists=hinted)) == LadderState(4, 1)
    lost = rung(5, Outcome.LOST, assists=hinted)
    assert LadderState(4, 1).after(lost) == LadderState(3)


def test_other_games_and_other_rungs() -> None:
    state = LadderState(4, 1)
    assert state.after(make()) is state
    assert state.after(rung(42)) is state
    # A game from another rung (an edited history) counts from that rung.
    assert state.after(rung(2, Outcome.LOST)) == LadderState(1, 1)
    assert state.current is RUNGS[4]


def test_climb_notices() -> None:
    assert Climb(LadderState(1), LadderState(2)).describe() == "Up to Rung 3 of 9."
    assert Climb(LadderState(1, 1), LadderState(0)).describe() == (
        "Down to Rung 1 of 9 (Beginner)."
    )
    assert "One more loss" in Climb(LadderState(1), LadderState(1, 1)).describe()
    assert Climb(LadderState(TOP), LadderState(TOP)).describe() == (
        "Still on Rung 9 of 9 (Master)."
    )


def test_the_ladder_reads_the_history_once_then_follows_new_games() -> None:
    history = [rung(1), rung(2), make()]
    reads = []

    def loader() -> list[GameRecord]:
        reads.append(1)
        return history

    ladder = Ladder(loader)
    assert reads == []
    new = rung(3, Outcome.LOST)
    history.append(new)  # already stored when the ladder first reads
    climb = ladder.add(new)
    assert climb == Climb(LadderState(2), LadderState(2, 1))
    assert ladder.add(make()) is None
    assert ladder.state == LadderState(2, 1)
    assert reads == [1]


def report(**rules: tuple[int, int]) -> dict[str, object]:
    results = {Rule(name): RuleResult(f, m) for name, (f, m) in rules.items()}
    return SkillReport(MappingProxyType(results)).to_json()


def analyzed(n: int, assisted: bool = False, **rules: tuple[int, int]) -> GameRecord:
    assists = (AssistKind.HINT_CELL,) if assisted else ()
    return replace(make(n, assists=assists), analysis=report(**rules))


def test_nothing_is_recommended_before_a_miss() -> None:
    assert recommended([]) is None
    assert recommended([make(), analyzed(1, Subset=(3, 0))]) is None


def test_the_drill_for_the_weakest_rule_is_recommended() -> None:
    records = [
        analyzed(1, Subset=(3, 1), Overlap=(1, 1)),
        # Assisted games do not count.
        analyzed(2, assisted=True, Subset=(0, 9)),
    ]
    assert recommended(records) is DRILLS[Rule.OVERLAP]


def test_only_recent_games_count_toward_the_recommendation() -> None:
    old = [analyzed(0, Overlap=(0, 5))]
    recent = [analyzed(n + 1, Subset=(1, 1)) for n in range(RECENT_GAMES)]
    assert recommended(old + recent) is DRILLS[Rule.SUBSET]
    assert recommended(old + recent[1:]) is DRILLS[Rule.OVERLAP]


# The recorder: drills and rungs go to the history only.


def recorder(tmp_path: Path) -> StatsRecorder:
    return StatsRecorder(tmp_path / "stats.json", wall=lambda: 5000.0)


def test_drill_games_are_recorded_under_their_mode_only(tmp_path: Path) -> None:
    rec = recorder(tmp_path)
    mode = DRILLS[Rule.SUBSET].mode
    rec.start(won_game(12.0), None, mode=mode)
    assert (rec.mode, rec.level) == (mode, None)
    result = rec.update(500.0)
    assert result is not None
    assert (result.mode, result.level, result.outcome) == (mode, None, Outcome.WON)
    assert result.seconds == 12.0 and result.new_best and not result.assisted
    (record,) = rec.history.records()
    assert (record.mode, record.level) == (mode, None)
    assert rec.stats.levels == {}
    assert rec.bests.get(mode.key) is not None
    assert rec.last_climb is None


def test_an_assisted_drill_win_is_no_best(tmp_path: Path) -> None:
    rec = recorder(tmp_path)
    rec.start(won_game(12.0), None, mode=DRILLS[Rule.ZERO].mode)
    rec.mark_assisted(AssistKind.PROOF)
    result = rec.update(500.0)
    assert result is not None and result.assisted and not result.new_best


def test_a_mode_is_only_for_drills_and_rungs(tmp_path: Path) -> None:
    rec = recorder(tmp_path)
    game = won_game(1.0)
    with pytest.raises(ValueError, match="only for games without a level"):
        rec.start(game, Level.BEGINNER, mode=RUNGS[0].mode)
    with pytest.raises(ValueError, match="only for games without a level"):
        rec.start(game, None, mode=Mode.of_level(Level.BEGINNER))


def test_rung_games_move_the_ladder(tmp_path: Path) -> None:
    rec = recorder(tmp_path)
    rec.start(won_game(12.0), None, mode=RUNGS[0].mode)
    rec.update(500.0)
    assert rec.last_climb == Climb(LadderState(0), LadderState(1))
    assert rec.ladder.state == LadderState(1)
    # Read back from the history by a fresh recorder.
    assert recorder(tmp_path).ladder.state == LadderState(1)
    rec.reset()
    assert rec.ladder.state == LadderState() and rec.last_climb is None


def test_abandon_records_a_started_game_once(tmp_path: Path) -> None:
    rec = recorder(tmp_path)
    game = Game.for_preset(RUNGS[0].preset, seed=4)
    rec.start(game, None, mode=RUNGS[0].mode)
    assert rec.abandon(1.0) is None  # nothing opened yet
    game.reveal(40, 0.0)
    result = rec.abandon(3.0)
    assert result is not None and result.outcome is Outcome.ABANDONED
    assert result.seconds is None
    assert rec.abandon(4.0) is None
    assert rec.last_climb == Climb(LadderState(), LadderState(0, 1))
