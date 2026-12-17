# Phase 1: game history and statistics

Status: in progress
Updated: 2026-12-16
Branch / worktree: feature/history at /Users/nsbajakian/Developer/ms5/.claude/worktrees/history

## Done
- Step 1 timed moves: Move.at, toggle_flag(cell, now), move JSON has 6 items, golden save regenerated (see git log)
- Steps 2-3: game/history.py, game/files.py, Stats.from_records, stats.json v2 cache with stamp, StatsRecorder appends records; CI passed

## Current step
Step 4: game/goals.py + goals in Statistics window (GoalStore lives in goals.json next to history dir; owned by App, not StatsRecorder, to avoid an import cycle).

## Next
2. game/history.py: GameRecord, summary metrics, storage (jsonl + xz), pruning
3. Stats derived from history; stats.json cache; StatsRecorder appends records; reset clears history
1. game/goals.py and goals in the Statistics window
2. CSV export menu item
3. overall_plan.md and CHANGELOG.md

## Decisions
- `Move.at` is the last field, default 0.0, to keep test churn small; every Game code path sets it.

- Outcome moved to game/history.py (re-exported from game). Stats cache is stats.json v2 with `stamp` (segments:active count:last id).
- wasted_clicks = non-fatal clicks opening nothing + 2 per reverted flag; no-op chords are not logged by Game so cannot be counted.
- Not-replayable games (no full move log) are stored as pruned records with an empty Summary.
- StatsRecorder.start gained `now` to time abandoned games; Session._install passes its clock (only session.py change).

## Open questions

## Last CI
not run yet
