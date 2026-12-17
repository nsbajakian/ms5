# Phase 2: settings and controls

Status: ready for review
Updated: 2026-12-17 (done)
Branch / worktree: phase-2-settings at /home/user/ms5-wt/phase-2

## Done
- README controls table and overall_plan.md Settings bullet
- UI: app dispatch via Bindings, MouseController, menus set_accelerator, Preferences window, zoom/ghost persistence, smoke step `preferences` passing
- game layer: game/bindings.py, game/mouse.py, game/settings.py with tests, 100% covered; removed CURSOR_KEYS and a_key_action (superseded by bindings) (see git log)

## Current step
None; the phase is done and waiting for review.

## Next
Integrator: review and merge.

## Decisions
- Key specs are canonical strings ("Mod+s", "Shift+a", "F2"); Mod is Cmd on macOS, Ctrl elsewhere. An action can have several default keys (open: space+Return; zoom in: plus+equal); rebinding replaces them with one.
- Shift+A (auto play) is its own binding, so a_key_action/AKey and CURSOR_KEYS were removed.
- With two-button chord on, both buttons act on release (so a chord cancels the single clicks); with open-on-release only the opening button waits.
- Zoom is stored as a factor (1.0), the UI snaps it to the nearest level.
- Bad bindings in a file reset all bindings; other bad values reset alone.

## Open questions
- CHANGELOG.md was left alone to avoid conflicts between phases; the integrator may add a line (Game > Preferences..., saved zoom and ghost toggle).
- Real macOS (app menu Preferences via tk::mac::ShowPreferences, Cmd modifier bits) and the Windows dark menu bar were not exercised; only Linux/Xvfb was.

## Last CI
- `python tools/ci.py`: passed (lint, types, tests 647 passed at 100% coverage, kernel 100%).
- `xvfb-run -a python tools/ci.py smoke`: passed (UI smoke test passed, 0 failures).
