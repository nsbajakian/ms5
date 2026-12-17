# Phase 2: settings and controls

Status: in progress
Updated: 2026-12-17
Branch / worktree: phase-2-settings at /home/user/ms5-wt/phase-2

## Done
- game layer: game/bindings.py, game/mouse.py, game/settings.py with tests, 100% covered; removed CURSOR_KEYS and a_key_action (superseded by bindings) (see git log)

## Current step
UI integration: ui/app.py dispatches `<Key>` through game.Bindings, mouse press/release through game.MouseController, menus get set_accelerator, ui/preferences_window.py.

## Next
1. App integration: load settings, bindings, mouse options, zoom/View persistence
3. Preferences window and menu labels
4. tools/ui_smoke.py, README, overall_plan.md
5. CI and smoke

## Decisions
- Key specs are canonical strings ("Mod+s", "Shift+a", "F2"); Mod is Cmd on macOS, Ctrl elsewhere. An action can have several default keys (open: space+Return; zoom in: plus+equal); rebinding replaces them with one.
- Shift+A (auto play) is its own binding, so a_key_action/AKey and CURSOR_KEYS were removed.
- With two-button chord on, both buttons act on release (so a chord cancels the single clicks); with open-on-release only the opening button waits.
- Zoom is stored as a factor (1.0), the UI snaps it to the nearest level.
- Bad bindings in a file reset all bindings; other bad values reset alone.

## Open questions

## Last CI
not run yet
