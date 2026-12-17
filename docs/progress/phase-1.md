# Phase 1: game history and statistics

Status: in progress
Updated: 2026-12-16
Branch / worktree: feature/history at /Users/nsbajakian/Developer/ms5/.claude/worktrees/history

## Done
- Steps 4-6: game/goals.py, GoalStore, goals in Statistics window, game/export.py CSV, Game menu 'Export history…'; smoke extended; CI and smoke passed
- Step 1 timed moves: Move.at, toggle_flag(cell, now), move JSON has 6 items, golden save regenerated (see git log)
- Steps 2-3: game/history.py, game/files.py, Stats.from_records, stats.json v2 cache with stamp, StatsRecorder appends records; CI passed

## Current step
Step 7: overall_plan.md and CHANGELOG.md, then final CI + smoke.

## Next
1. docs (overall_plan.md design + deviations, CHANGELOG Unreleased)
2. final CI and smoke, set Status ready for review, report

## Decisions
- `Move.at` is the last field, default 0.0, to keep test churn small; every Game code path sets it.

- Outcome moved to game/history.py (re-exported from game). Stats cache is stats.json v2 with `stamp` (segments:active count:last id).
- wasted_clicks = non-fatal clicks opening nothing + 2 per reverted flag; no-op chords are not logged by Game so cannot be counted.
- Not-replayable games (no full move log) are stored as pruned records with an empty Summary.
- StatsRecorder.start gained `now` to time abandoned games; Session._install passes its clock (only session.py change).

## Open questions

## Last CI
python tools/ci.py: passed after step 3 (smoke not yet run)
