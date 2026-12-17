# Phase 6: marks and overlays

Status: in progress
Updated: 2026-12-17
Branch / worktree: phase-6-marks at /home/user/ms5-wt/phase-6

## Done
- Steps 1-6 done (game layer, replay, bindings/mouse/settings, overlays, session, UI); tools/ci.py passes

## Current step
Step 7: tools/ui_smoke.py, README, overall_plan.md; then smoke and final CI.

## Next
1. Moves and Game marks (+ tests)
2. Replay judging of marks; history/bests ignore marks
3. Bindings (mark_cell, key m), MouseOptions.cycle_mark, settings
4. game/effective.py (effective numbers) + settings toggle
5. FLAG_CHECK assist (Session.flag_warnings)
6. UI: board_view, app menus, preferences, theme
7. tools/ui_smoke.py, README, overall_plan.md
8. CI + smoke

## Decisions
- Marks are not a save field: they are folded from the recorded moves
  (a mark on a flagged cell records UNFLAG then MARK, and the reverse
  records UNMARK then FLAG, so existing flag folds stay correct; opening
  a cell clears its mark without a move).
- Mouse: with the cycle option the flag button emits MouseAction.CYCLE;
  Game.cycle decides hidden -> flag -> mark -> hidden.

## Open questions
- None yet.

## Last CI
not run yet
