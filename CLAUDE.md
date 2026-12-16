# ms5: notes for Claude

No-guess, proof-certified Minesweeper in Python. See `README.md` for
usage and `overall_plan.md` for the design, roadmap status and
deviations. `docs/benchmarks.md` and `docs/mutation.md` hold measurements.

## Conventions

- All code is Python. Numba is allowed (used in `solver/fast.py`).
- The target is Python 3.14 (`requires-python >= 3.14`). Set up with:
  - `python3.14 -m venv .venv && source .venv/bin/activate`
  - `pip install -r requirements.txt` (same as `pip install -e ".[dev]"`)
- CI stages live in one place, `tools/ci.py`; the GitHub workflow calls
  them:
  - `python tools/ci.py` runs lint, types, tests and kernel.
  - `python tools/ci.py smoke` runs the UI smoke test (needs Tk and a
    display; on Linux use `xvfb-run -a`).
  - The other stages are `lint`, `types`, `tests`, `kernel` and `warm`.
- Coverage must stay at 100% statement and branch. `solver/fast.py` is
  measured separately with `NUMBA_DISABLE_JIT=1` (the `kernel` stage).
- Google-style docstrings, enforced by `tools/audit_docstrings.py`.
- US English spelling everywhere: code, comments, docs, UI text and
  commit messages (neighbor, color, center, analyze, behavior, canceled).
  The one exception is the golden-test key `centre`, which stays until
  the golden data is regenerated.
- The menu bar is described once in `ui/app.py` (`App._menus`) and built
  by `ui/menus.py`: native `tk.Menu` on macOS and Linux, a dark custom
  bar (`DarkMenuBar`) on Windows.
- Golden tests (`tests/generator/test_golden.py`) pin boards, proofs and
  the save format for fixed seeds. Changing generation changes them, and
  regenerating needs a deliberate decision from the user.
- The Python `Solver` is the source of truth for published proofs; the
  Numba scorer must match it exactly (parity tests).

## How the user wants work done

- Ask before every merge into `main` and every push.
- Do not create subagents; do work directly unless the user asks for
  subagents again.
- Verify claims yourself (run CI and the smoke test) before reporting
  something as done; report failures honestly.
- Leave other sessions' branches and worktrees alone, e.g.
  `claude/codebase-refactor-readability-*`.

## Status (2026-12-16)

The roadmap R0–R9 is complete. Of the improvement list, these are on
`main`:

| # | Change |
|---|---|
| 2 | Incremental redraw |
| 3 | Optional thread backend; processes are the default |
| 4, 6 | CI stages and worksteal |
| 5 | UI split |
| 7 | `KnowledgeState` |
| 10 | Statistics |
| 11 | High-DPI scaling and keyboard play |
| 12 | Proof graph |
| 13 | Release builds |
| 14 | Mutation tests |
| 15 | Load timer and Cmd+Q shutdown |
| 16 | Replay analysis (move history in saves, `game/replay.py`, `ui/replay_window.py`) |

Remaining:
- **#8, generator internals:**
  - Replace the `counters` dict and closure in `generator/generate.py`
    (`run_attempt` / `_search`) with a small dataclass.
  - Drop the redundant `ProofNode.proof_step_index` field in
    `analysis/proof_graph.py`, and update its callers and tests.
  - Behavior must not change; the golden tests must pass unchanged.
- **Worker watchdog (optional):** a parent-death watchdog for
  generator worker processes in `generator/generate.py`.
- **Not yet verified:** the release workflow, i.e. the Windows `.exe`
  build, until a `v*` tag is pushed or `release.yml` is run manually.

## Handoff (2026-12-16)

State of `main` after the replay-analysis work (#16):

- The repository is `nsbajakian/ms5` (renamed from ms4). Saves use the
  `.ms5.json` extension and the plan is "Minesweeper 5.0"; Open still
  lists old `.ms4.json` saves (same format). The statistics override is
  still the `MINESWEEPER4_STATS` environment variable.
- Replay analysis lives in `game/moves.py` (move log and its JSON form),
  `game/replay.py` (analysis, narration, `ReplayBoard`) and
  `ui/replay_window.py`. The design is in `overall_plan.md` under Game
  Features and Implementation Deviations.
- Saves carry an optional `moves` key, including `flag` and `unflag`
  moves. Saves without it still load but cannot be replayed, and a game
  continued from one never writes a partial history.
- The golden save was regenerated twice for this (it only gained
  `moves`); the golden boards and proofs did not change.
- Replay is refused until the game is over, so it cannot act as a hint,
  and it does not mark a game as assisted.
- Analysis runs in a background thread. Probabilities come from
  `ProbabilityEngine`; suggestions come from the Python `Solver`.
- The last full run (CI stages plus the smoke test) passed before the
  rename commit; the rename only touched this file.
