# Phase 3: training (3a scorer, 3b drills and ladder)

Status: 3a merged into feature/practice; 3b not started (Wave C)
Updated: 2026-12-16
Branch / worktree: feature/scorer at .claude/worktrees/scorer

## Done
- 3a: per-rule step counts in the Numba scorer (`FastScore.steps_by_rule`),
  `Difficulty.focus` and `min_focus_steps`, focus kept in saves (this commit)

## Current step
None.

## Next
1. 3b: drill mode, progression ladder, "Recommended" drill (use
   `game.skills.totals` and `weakest_rule`; pass `Mode` through
   `StatsRecorder.start`).

## Decisions
- `deficit_from_counts` takes per-rule counts in `Rule` order; per-tier counts
  are derived (`FastScore.steps_by_tier`), so presets score exactly as before
  (golden boards unchanged).
- A focus rule above the tier ceiling raises `ValueError` when built.

## Open questions
- None.

## Last CI
`tools/ci.py`: passed (lint, types, tests, kernel), 2026-12-16.
