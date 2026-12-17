# Phase 5a: personal bests and ghost

Status: in progress
Updated: 2026-12-16
Branch / worktree: feature/bests at /Users/nsbajakian/Developer/ms5/.claude/worktrees/bests

## Done
- game/bests.py, StatsRecorder.bests/listeners/last_comparison/level, Session.ghost and notice, tests (lint/types/tests pass, 100%)

## Current step
3. UI: View menu checkbutton, ghost strip (ui/ghost_strip.py) updated on the tick; smoke steps in tools/ui_smoke.py.

## Next
4. Statistics window shows the best's splits.
5. Docs (overall_plan.md, README.md); full CI + smoke.

## Decisions
- UI is not under coverage; UI checks are steps in tools/ui_smoke.py (coordinator's correction).
- StatsRecorder.listeners (same name/place as the coordinator's) calls the book's add after history.append; the book skips that id when loading lazily.
- BestBook is loaded lazily from the history, then updated incrementally by add().

## Open questions

## Last CI
