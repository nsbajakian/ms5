# Phase 5: spaced repetition (feature 20)

Status: in progress
Updated: 2026-12-17
Branch / worktree: phase-5-review at /home/user/ms5-wt/phase-5

## Done
- (nothing yet)

## Current step
1. game/review.py (Leitner fold)

## Next
2. Puzzle.tier, quiz_from_position, tier in quiz attempt data
3. Review dealer in game/review.py or puzzles.py; "review": true in data
4. UI: Training > Review due puzzles…, window title, empty text
5. tools/ui_smoke.py step; README and overall_plan.md
6. Full CI and smoke

## Decisions
- ui/menus.py has no relabel (only set_enabled/set_accelerator, entries are
  found by label), so the Training entry keeps a fixed label.

## Open questions
- none yet

## Last CI
not run yet
