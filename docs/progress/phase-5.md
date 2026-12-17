# Phase 5: spaced repetition (feature 20)

Status: in progress
Updated: 2026-12-17
Branch / worktree: phase-5-review at /home/user/ms5-wt/phase-5

## Done
- game/review.py (schedule, rebuild, dealer, runner, empty text), Puzzle.tier, quiz_from_position, tier and review in attempt data, tests (100% on game.review and game.puzzles)

## Current step
4. UI: Training > Review due puzzles…, window title, empty text (runner kind None = review)

## Next
5. tools/ui_smoke.py step; README and overall_plan.md
6. Full CI and smoke

## Decisions
- ui/menus.py has no relabel (only set_enabled/set_accelerator, entries are
  found by label), so the Training entry keeps a fixed label.

## Open questions
- none yet

## Last CI
not run yet
