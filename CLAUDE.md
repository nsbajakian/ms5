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
- Subagents: only for the Sonnet phases of `docs/feature_plan.md`, as the
  user asked; otherwise do work directly.
- Verify claims yourself (run CI and the smoke test) before reporting
  something as done; report failures honestly.
- Leave other sessions' branches and worktrees alone, e.g.
  `claude/codebase-refactor-readability-*`.

## In progress: practice and progress features (2026-12-16)

The plan is `docs/feature_plan.md`, with its status at the top. Work happens on
the integration branch `feature/practice`, with per-phase worktrees under
`.claude/worktrees/`. The user asked for Sonnet subagents for the Sonnet
phases, run in parallel. Every phase keeps `docs/progress/phase-<n>.md`
(protocol in `docs/progress/README.md`) because usage limits can stop
an agent at any time.

Waves A, B and C (Phases 1, 4, 3a, 2, 5a, 3b and 5b) and Phase 6
(release v0.2.0: `game/version.py` and the `CHANGELOG.md` section) are
merged into `main` (0400bb7); CI and the smoke test pass on `main`.
v0.2.0 (f05c930) was tagged, pushed and published on 2026-12-16 with the
Windows zip; the release workflow passed. The feature plan is complete. Training lives in `game/training.py` (Training menu) and charts
in `game/charts.py` and `ui/charts_window.py`.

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
| 8 | Generator internals (`_Scorer` dataclass, no `ProofNode.proof_step_index`) |
| 10 | Statistics |
| 11 | High-DPI scaling and keyboard play |
| 12 | Proof graph |
| 13 | Release builds |
| 14 | Mutation tests (extended to `game/replay.py`, `stats.py`, `save.py` and `generator/difficulty.py`) |
| 15 | Load timer and Cmd+Q shutdown |
| 16 | Replay analysis (move history in saves, `game/replay.py`, `ui/replay_window.py`) |
| 17 | Worker watchdog (`watch_parent` in `generator/generate.py`) |
| Plan 3 | Undo a losing click, for practice (`Game.undo`, the `undo` move kind) |
| Plan 4 | UI decisions under test coverage (`game/session.py`, `game/cursor.py`); numbered as in `docs/improvement_plan.md` |

Release workflow: verified on 2026-12-16 by a manual run of
`release.yml` on `main` (run 49919809418, commit 1b760f7). The Windows
and macOS builds and their `--self-test` passed. The workflow now builds
Windows only (macOS runners queued too long); macOS builds are local,
with `packaging/build.py`. The first tagged release, v0.1.0 (5a4619f),
was published on 2026-12-16 with the Windows zip.

The version is written only in `game/version.py`; a release tag must
match it, and `CHANGELOG.md` needs a section for it (a test checks).

Nothing from the roadmap, the improvement list or
`docs/improvement_plan.md` remains.

## Handoff (2026-12-16)

State of `main` after the replay-analysis work (#16):

- The repository is `nsbajakian/ms5`. Saves use the `.ms5.json`
  extension, the plan is "Minesweeper 5.0", and the statistics override
  is the `MS5_STATS` environment variable. This is a personal project:
  the ms4 names were dropped with no migration.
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
