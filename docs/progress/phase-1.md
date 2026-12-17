# Phase 1: positions and puzzles

Status: ready for review
Updated: 2026-12-17
Branch / worktree: phase-1-positions at /home/user/ms5

## Done
- game/positions.py, game/practice_log.py, game/puzzles.py with tests at 100%

## Current step
UI: puzzle window, Training menu entries, smoke steps.

## Next
1. ui/puzzle_window.py and Training > Find the move / Flash quiz.
2. Practice log next to the history (StatsRecorder's history directory parent / "practice").
3. Smoke test steps; README and overall_plan.md.
4. Full CI and smoke.

## Decisions
- Puzzle positions show no flags (the solver ignores them).
- Quiz positions prefer points just before a top-tier proof step; at most 8 required cells when possible.
- Find the move: a puzzle with a correct attempt in the log is not dealt again (Phase 5 brings it back for review).

## Open questions
- None.

## Last CI
python tools/ci.py: pass. xvfb-run -a python tools/ci.py smoke: pass.
