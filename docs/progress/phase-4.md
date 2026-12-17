# Phase 4: practice assist

Status: ready for review
Updated: 2026-12-16
Branch / worktree: feature/assist at /Users/nsbajakian/Developer/ms5/.claude/worktrees/assist

## Done
- Hint ladder, safety check, tests, smoke step, docs (see git log)

## Current step
None.

## Next
Integrator review and merge.

## Decisions
- New module `game/practice.py` (HintLevel, partial descriptions, open_targets, proven_safe) keeps session.py changes small.
- `Session.hint()` still returns a Hint; the level's outline is in `Session.hint_highlight` (UI reads it).
- Safety check is `Session.needs_confirmation(cell)`, called by `App.open_cell` before `Session.open_cell`; it marks SAFETY_CHECK itself when it returns True. Dialog is injectable as `App.ask_risky`.
- Ladder resets on any move (keyed on game and move count, flags included), undo and new game. A hint with no deduction does not advance it.
- Wrong-flag warning shows only at the cell level.
- "Provably safe" is the union of safe conclusions of Solver.solve(knowledge()) steps.

## Open questions
- Merge: session.py gained hint rewrite, needs_confirmation, three attributes; undo resets two.

## Last CI
tools/ci.py and tools/ci.py smoke passed.
