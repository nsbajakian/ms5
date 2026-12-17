# Phase 5b: charts

Status: in progress
Updated: 2026-12-16
Branch / worktree: feature/charts at /Users/nsbajakian/Developer/ms5/.claude/worktrees/charts

## Done
- game/charts.py + tests/game/test_charts.py (100% covered), exported from game/__init__ (WIP commit below)

## Current step
ui/charts_window.py (Tk canvas), menu entry, smoke step.

## Next
1. ui/charts_window.py + menu + smoke step
3. docs, CI, smoke

## Decisions
- Counted games: unassisted games of one Mode.key, any outcome (abandoned = played, breaks streaks), as in stats. x = game number among them; range 'last N' keeps numbers.
- Splits need moves, so pruned records are skipped there only.

## Open questions

## Last CI
not run
