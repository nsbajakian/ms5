# Phase 3: replay additions (features 29, 30, 31)

Status: ready for review
Updated: 2026-12-17
Branch / worktree: phase-3-replay at /home/user/ms5-wt/phase-3

## Done
- 31: analysis/min_clicks.py, Summary.min_clicks/efficiency (tolerant read), win notice, Statistics Efficiency column, replay end text (e0117f5).
- 30 and 29 pure logic: game/thinking.py, game/proof_run.py with tests.
- UI: Thinking time and Proof's run checkboxes in ui/replay_window.py, BoardView `fills`, HEAT_COLORS in theme.
- tools/ui_smoke.py exercises both toggles; README controls table and overall_plan.md updated.

## Current step
Finished.

## Next
Review and merge.

## Decisions
- Efficiency stored for wins only; min_clicks for any full record. It can exceed 100% (chords).
- Win notice efficiency ("; min N clicks, P%") shown only when the win has a best-time comparison (unassisted level wins); changed one assertion in tests/game/test_session.py (endswith " s on your best" -> contains + endswith "%").
- Heat levels: 5, square-root scale of the longest pause; the first move has no pause (not shaded).
- Proof's run compares by stage (cells one move / one proof step opened count as together), threshold 25 points, at most 8 regions.
- Replay's smoke heatmap check injects synthetic pauses because the scripted game opens nothing after its first click.
- Statistics window: new "Efficiency" column = mean over unassisted wins per level.

## Open questions
- Should assisted wins also show efficiency in the win notice? Currently not (notice only appears for best-time comparisons).
- The win notice for a new best now carries splits plus efficiency; on a Beginner-width board it may need the full two lines.

## Last CI
`python tools/ci.py`: passed (lint, types, tests 554 at 100% coverage, kernel 100%).
`xvfb-run -a python tools/ci.py smoke`: passed.
