# Phase 5: spaced repetition (feature 20)

Status: ready for review
Updated: 2026-12-17
Branch / worktree: phase-5-review at /home/user/ms5-wt/phase-5

## Done
- game/review.py: schedule, due_count, rebuild, review_dealer, empty_text, review_runner
- Puzzle.tier, quiz_from_position, tier (quiz) and review (review runs) in attempt data; PuzzleRunner kind may be None (a review)
- UI: Training > Review due puzzles…, window titled Review (Done button, no level menu)
- tools/ui_smoke.py step (seeds a wrong find attempt 2 days old)
- README controls table and overall_plan.md "Review" bullet

## Current step
none

## Next
Integrator review and merge.

## Decisions
- ui/menus.py cannot relabel an entry (only set_enabled/set_accelerator,
  entries are found by label), so the Training entry keeps the fixed label
  "Review due puzzles…" and shows no due count.
- A review runner is a PuzzleRunner with kind None; its attempts get
  "review": true; the attempt keeps the puzzle's own kind and key.
- An item dealt in a sitting is not dealt again in it (so Next cannot loop
  on a skipped item).
- A quiz attempt without a valid tier is rebuilt at tier 3; a position that
  proves nothing at its tier is skipped by the dealer.
- Items are keyed by (kind, key); other kinds in the log are ignored.

## Open questions
- The plan said "Training > Review (N due)"; a due count in the label would
  need a relabel method on MenuBar (both bars). Left out for now.

## Last CI
`python tools/ci.py`: passed (lint, types, tests 765 passed, kernel), 100% coverage.
`xvfb-run -a python tools/ci.py smoke`: passed.
