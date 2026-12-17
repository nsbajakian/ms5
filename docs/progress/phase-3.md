# Phase 3: training (3a scorer, 3b drills and ladder)

Status: 3b in progress
Updated: 2026-12-16
Branch / worktree: feature/training at .claude/worktrees/training

## Done
- 3a: per-rule step counts in the Numba scorer (`FastScore.steps_by_rule`),
  `Difficulty.focus` and `min_focus_steps`, focus kept in saves (merged)

## Current step
1. Benchmark drill and rung boards (sizes, focus counts) for generation time.

## Next
2. `game/training.py`: `Drill` per rule, ladder `RUNGS`, `Ladder` derived
   from the history, `recommended(records)`.
3. `StatsRecorder.start(..., mode=)`; `Recorded` carries the mode; ghost by
   mode.
4. `Session`: `start_drill`, `start_ladder`, New Game repeats the mode;
   `Game.for_preset`.
5. UI: Training menu, smoke checks.
6. Docs: overall_plan.md, README.md; CI and smoke.

## Decisions
- `deficit_from_counts` takes per-rule counts in `Rule` order; per-tier counts
  are derived (`FastScore.steps_by_tier`), so presets score exactly as before
  (golden boards unchanged).
- A focus rule above the tier ceiling raises `ValueError` when built.

## Open questions
- None.

## Last CI
`tools/ci.py`: passed (lint, types, tests, kernel), 2026-12-16 (3a).
