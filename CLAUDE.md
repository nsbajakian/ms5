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
- UI styling lives only in `ui/theme.py`, `ui/style.py` and
  `ui/widgets.py` (board fonts in `ui/scaling.py`): `tools/audit_style.py --strict` (in `lint`) fails on
  a color literal, font tuple, classic Tk control or numeric padding
  anywhere else in `ui/`. Add a token or helper there instead.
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

- Push without asking. Ask before any merge into `main` other than a
  reviewed pull request.
- Claude is the project's pull request reviewer: review each open PR,
  comment and resolve threads as needed, and merge it (merge commit,
  head branch kept) when every check passes, it has no conflicts and
  the review finds no problems. Otherwise comment instead of merging.
- No subagents for now (the user is near the usage limit): do every
  phase of `docs/feature_plan.md` directly, Sonnet phases included,
  until the user says otherwise.
- Verify claims yourself (run CI and the smoke test) before reporting
  something as done; report failures honestly.
- Leave other sessions' branches and worktrees (`claude/*`) alone.
- Say when it is a good time to /clear: after each phase merges and CI
  passes, before starting the next one. Always write the next
  session's prompt before suggesting /clear.

## State (2026-12-22)

v0.4.0 is published: the `v0.4.0` tag is on 9015043 and the GitHub
release has the macOS and Windows builds. It added the crash log, macOS
CI and builds, board codes, the `ms5` command-line tool, expected time,
hex boards and scheduled mutation testing (`docs/plan_0.4.md` is
complete and the mutation baseline is recorded). v0.5 has no plan yet.
Later changes go under `## Unreleased` at the top of `CHANGELOG.md`.

## Facts the code does not explain

- Personal project: saves use `.ms5.json`, the statistics override is
  `MS5_STATS`, and old formats are dropped with no migration code.
- A game save's request is either seeded (`seed`, `difficulty`) or a
  layout from the board editor (`layout`, `name`); a `layout` key makes
  it a layout request. Custom boards live in `boards.json`, and their
  games are the mode `custom:<name>`. Level games played with Game >
  No chording are the mode `nochord:<level>`, and with Game > Hex boards
  the mode `hex:<level>` (a save's request then has `"hex": true`).
- Replay is refused until the game is over, so it cannot act as a hint,
  and it does not mark a game as assisted.
- Replay analysis takes probabilities from `ProbabilityEngine` and
  suggestions from the Python `Solver`.
- Long work with subagents keeps `docs/progress/phase-<n>.md` (protocol
  in `docs/progress/README.md`), because usage limits can stop an agent
  at any time; the file is deleted when the phase merges.
