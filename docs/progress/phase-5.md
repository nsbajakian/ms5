# Phase 5b: charts

Status: ready for review
Updated: 2026-12-16
Branch / worktree: feature/charts at /Users/nsbajakian/Developer/ms5/.claude/worktrees/charts

## Done
- ui/charts_window.py, Game > Charts…, smoke step charts_window, README and overall_plan.md
- game/charts.py + tests/game/test_charts.py (100% covered), exported from game/__init__ (WIP commit below)

## Current step
None; finished.

## Next
1. ui/charts_window.py + menu + smoke step
3. docs, CI, smoke

## Decisions
- Counted games: unassisted games of one Mode.key, any outcome (abandoned = played, breaks streaks), as in stats. x = game number among them; range 'last N' keeps numbers.
- Splits need moves, so pruned records are skipped there only.

## Open questions

## Last CI
tools/ci.py passed (488 tests, 100% coverage); tools/ci.py smoke passed.
