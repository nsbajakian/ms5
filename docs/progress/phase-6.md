# Phase 6: marks and overlays

Status: ready for review
Updated: 2026-12-17
Branch / worktree: phase-6-marks at /home/user/ms5-wt/phase-6

## Done
- Game layer: MoveKind.MARK/UNMARK, Game.marks/toggle_mark/cycle, restore folds marks from moves
- Replay judges marks (mirrored flags); history, bests and skills ignore marks
- Binding mark_cell (M), MouseOptions.cycle_mark + MouseAction.CYCLE, settings effective_numbers
- game/overlays.py (effective_numbers, flag_warnings), AssistKind.FLAG_CHECK, Session.flag_warnings/mark_cell/cycle_cell
- UI: board view marks/numbers/warnings, menus, preferences checkbox, theme colors
- tools/ui_smoke.py step marks_and_overlays; README and overall_plan.md

## Current step
None.

## Next
Review and merge.

## Decisions
- Marks are not a save field: they are folded from the recorded moves.
  A mark on a flagged cell records UNFLAG then MARK (and the reverse),
  so existing flag folds stay correct; opening a cell clears its mark
  without a move.
- Mouse: with the cycle option the flag button emits MouseAction.CYCLE;
  Game.cycle decides hidden -> flag -> mark -> hidden.
- A save without moves (old format) restores no marks.
- Effective numbers show "0" for a satisfied number; an opened zero shows
  only when a flag touches it (then negative).
- FLAG_CHECK is marked each time the check runs in a game in progress
  (like the probability overlay), and reuses the safety check's cached
  proven-safe set.

## Open questions
- None.

## Last CI
`python tools/ci.py`: passed (lint, types, tests at 100% coverage, kernel).
`xvfb-run -a python tools/ci.py smoke`: passed.
