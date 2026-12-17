# Phase 5a: personal bests and ghost

Status: in progress
Updated: 2026-12-16
Branch / worktree: feature/bests at /Users/nsbajakian/Developer/ms5/.claude/worktrees/bests

## Done

## Current step
1. game/bests.py (splits, curve, BestBook, comparison text, ghost state) with tests.

## Next
2. Wire BestBook into StatsRecorder/Session (notice with splits, ghost()).
3. UI: View menu "Ghost of best run", progress strip, tick update.
4. Statistics window shows the best's splits.
5. Docs (overall_plan.md, README.md); full CI + smoke.

## Decisions
- BestBook is loaded lazily from the history, then updated incrementally by add().

## Open questions

## Last CI
