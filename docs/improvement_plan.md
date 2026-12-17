# Plan: six changes to improve ms5

Status (2026-12-16): change 1 is done and on `main` (3d2a558). Change 2
is done and on `main` (45d7849); the Numba cache is not shipped (your
decision), and the release workflow now builds Windows only. Change 4
is done and on `main` (f37bdc2):
- Part 1, game flow: done. `game/session.py` (`Session`) holds new
  game, first-click generation and loading as background work, saving,
  the status line and timer, and the best-time notice; 100% covered.
- Part 2, assists: done. `Session` decides which uses mark the game
  assisted, holds the probability cache and the "(probabilities
  unavailable)" note, formats hint and auto-step text, and gates the
  proof and replay. `ui/assist.py` keeps only the panel, highlight and
  auto-play timer. Behavior changes: the proof graph now marks the
  game assisted (the list already did); hints and auto steps before the
  first click no longer do; assists are ignored while busy; the
  probability note no longer vanishes on the next timer tick.
- Part 3, keyboard: done. `game/cursor.py` holds `KeyboardCursor`
  (first appearance under the pointer or in the middle, clamping,
  hiding on mouse use) and `a_key_action` (A versus Shift+A);
  `BoardView` no longer keeps cursor state and is passed the cell to
  draw. No behavior change.

Change 3 is done and on `main`. The loss stays counted as played, and the retried game records
nothing more, not even in the assisted columns.

Change 5 is done and on `main` (2594500); results are in
`docs/mutation.md`.

Change 6 is done and on `main` (5a4619f): v0.1.0 is tagged and published
on GitHub with the Windows build. All six changes are done.

## 1. Finish the ms4 → ms5 rename (no migration) — done
- Change the stats folder (`APP_DIR` in `game/stats.py`) to `ms5`. Old statistics are left behind.
- Rename `MINESWEEPER4_STATS` to `MS5_STATS`, with no alias.
- Rename the package in `pyproject.toml`, the macOS bundle identifier (`packaging/minesweeper.spec`), and the README heading.
- Drop the `.ms4.json` entry from Open, and remove the stale `minesweeper4.egg-info`.
- Update the tests, CLAUDE.md and `overall_plan.md` to match.

- **Model:** Sonnet 5.5, low effort. It is a mechanical rename, and grep plus CI catch any misses.
- **Usage:** small, one short session.

## 2. Don't let the first board wait for the worker pool — done
- The app warms the process pool in the background, but the board is only generated on the first click.
- The Windows self-test took 8.6 s to start the pool, so a quick first click can stall.
- If the pool isn't ready yet, generate in this process instead (sequential Expert p50 is 39 ms). The resulting boards are identical either way.
- Also check whether shipping the Numba cache inside the built app cuts that start time.

- **Model:** Opus 5.5, high effort. It involves threads and the pool's state, and the boards must stay identical.
- **Usage:** medium, one session, including a release-workflow run to measure Windows start-up.

## 3. Undo a losing click (practice) — done
- After a loss, offer Undo: go back to just before the fatal move, and mark the game as assisted.
- Assisted games already stay out of the records, and the move log in `game/moves.py` is enough to rebuild the earlier position.
- Replay analysis keeps working on the full history, including the undone move.

- **Model:** Sonnet 5.5, high effort. It touches `Game` state and the move log, but in tested code.
- **Usage:** small to medium, one session.

## 4. Move UI logic under test coverage — done
- `ui/` (about 2,400 lines; `ui/app.py` alone is 721) and `main.py` are outside the 100% coverage gate.
- Move the parts that make decisions out of `App` into a tested `game/` controller: new game and load flow, when the timer runs, assisted marking, notices.
- Keep `ui/` limited to drawing and passing input on, which is the rule `overall_plan.md` already states.

- **Model:** Opus 5.5, high effort. It is the largest refactor and needs care to keep the UI behaving the same.
- **Usage:** large; split it into 2–3 sessions, one area of `App` at a time, with the smoke test after each.

## 5. Extend mutation testing past the solver — done
- `docs/mutation.md` covers only the solver modules and `proof/checker.py`.
- Run it on `game/replay.py`, `game/stats.py`, `game/save.py` and `generator/difficulty.py`, add tests for any mutant that survives and isn't equivalent, and record the results.

- **Model:** Sonnet 5.5, medium effort. Running the mutants is long but cheap in tokens; Opus is only worth it if judging which survivors are equivalent gets hard.
- **Usage:** medium, mostly waiting on mutation runs.

## 6. First tagged build (v0.1.0) — done
- Take the version from one source, used by both `pyproject.toml` and the built app, and add a short CHANGELOG.
- Add a Windows version of the orphaned-worker test (via a process-handle check), so the watchdog is tested there too.
- Pushing the `v0.1.0` tag publishes a GitHub Release; I'd ask you before that step.

- **Model:** Sonnet 5.5, medium effort. It is packaging and CI work; the Windows test is checked by CI runs.
- **Usage:** small to medium, mostly waiting on CI.

## How I'd work
- Each change goes on its own branch, with CI and the smoke test run before I report it. I ask before every merge and push.
- Usage sizes are rough estimates: small is under about 30 tool calls, medium about 30–80, large more. Effort means the `/effort` level.
- Order by value: 1, 2, 4, 3, 5, 6 (these are the section numbers). Doing 4 before 3 makes 3 easier to test.
- None of these changes alters generation, so the golden tests stay unchanged.
