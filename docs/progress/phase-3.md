# Phase 3: replay additions (features 29, 30, 31)

Status: in progress
Updated: 2026-12-17
Branch / worktree: phase-3-replay at /home/user/ms5-wt/phase-3

## Done
- 31: analysis/min_clicks.py, Summary.min_clicks/efficiency (tolerant read), win notice, stats Efficiency column, replay end text (e0117f5). Tests + mypy pass.

## Current step
UI for 30 and 29 in ui/replay_window.py (+ BoardView fills param, theme colors), then smoke, README, overall_plan, CI.

## Next
0. (pure game/thinking.py and game/proof_run.py with tests are done and committed)
2. 30 heatmap
3. 29 proof run beside yours
4. smoke, README, overall_plan, CI

## Decisions
- Efficiency stored for wins only; min_clicks for any full record. Can exceed 100% (chords).
- Win notice efficiency shown only when the win has a best-time comparison (unassisted level wins); changed one assertion in test_session (endswith -> contains).

## Open questions

## Last CI
