# Phase 3: training (3a scorer, 3b drills and ladder)

Status: ready for review (3b)
Updated: 2026-12-16
Branch / worktree: feature/training at .claude/worktrees/training

## Done
- 3a: per-rule step counts in the Numba scorer (`FastScore.steps_by_rule`),
  `Difficulty.focus` and `min_focus_steps`, focus kept in saves (merged)

## Current step
None. 3b done: `game/training.py`, session and recorder modes, Training
menu, smoke steps, docs (commits a1f8725, 800bb42 and the last one).

## Next
1. Merge into feature/practice (the integrator).

## Decisions
- `deficit_from_counts` takes per-rule counts in `Rule` order; per-tier counts
  are derived (`FastScore.steps_by_tier`), so presets score exactly as before
  (golden boards unchanged).
- A focus rule above the tier ceiling raises `ValueError` when built.

- Drills are 9x9 with measured focus counts; the ladder has 9 rungs (the
  presets plus four between). An abandoned or assisted loss counts toward
  moving down; an assisted win changes nothing (see overall_plan.md).

## Open questions
- None.

## Last CI
`tools/ci.py` and `tools/ci.py smoke`: passed, 2026-12-16 (3b).
