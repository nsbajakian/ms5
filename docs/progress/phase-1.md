# Phase 1: game history and statistics

Status: in progress
Updated: 2026-12-16
Branch / worktree: feature/history at /Users/nsbajakian/Developer/ms5/.claude/worktrees/history

## Done
- Step 1 timed moves: Move.at, toggle_flag(cell, now), move JSON has 6 items, golden save regenerated (see git log)

## Current step
Step 2: game/history.py.

## Next
2. game/history.py: GameRecord, summary metrics, storage (jsonl + xz), pruning
3. Stats derived from history; stats.json cache; StatsRecorder appends records; reset clears history
4. game/goals.py and goals in the Statistics window
5. CSV export menu item
6. overall_plan.md and CHANGELOG.md

## Decisions
- `Move.at` is the last field, default 0.0, to keep test churn small; every Game code path sets it.

## Open questions

## Last CI
not run yet
