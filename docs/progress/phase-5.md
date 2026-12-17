# Phase 5a: personal bests and ghost

Status: ready for review
Updated: 2026-12-16
Branch / worktree: feature/bests at /Users/nsbajakian/Developer/ms5/.claude/worktrees/bests

## Done
- game/bests.py, StatsRecorder.bests/listeners/last_comparison/level, Session.ghost and notice, tests
- ui/ghost_strip.py, View > Ghost of best run, splits in the Statistics window, smoke steps
- docs (overall_plan.md, README.md)

## Current step
Finished.

## Next
Integrator: merge, update docs/feature_plan.md and CLAUDE.md status.

## Decisions
- UI is not under coverage; UI checks are steps in tools/ui_smoke.py.
- StatsRecorder.listeners (same name/place as the coordinator's) calls BestBook.add after history.append; the book skips that id when loading lazily.
- Notice splits may be clipped on narrow boards (status bar is two lines).

## Open questions
- The coordinator's listeners line in StatsRecorder will conflict textually with mine (identical intent); keep one.

## Last CI
python tools/ci.py: passed (lint, types, tests 100%, kernel 100%).
python tools/ci.py smoke: UI smoke test passed.
