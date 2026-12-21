# Plan: seven changes for v0.4.0

Requested on 2026-12-21: hex boards, expected time, macOS in CI and
releases, board codes, a command-line tool, scheduled mutation testing
and a crash log. Each phase is its own pull request from `main-ero913`,
reviewed and merged before the next starts. Changes go under
`## Unreleased` in `CHANGELOG.md`.

## Status (2026-12-21)
- Phases 1 to 4 are done on `main-ero913` (one pull request, since
  Phase 1's mutation baseline came last). Phases 5 and 6 are next.

## Decided
- Level generation does not change for square boards, so the golden
  boards, proofs and saves stay valid. Hex boards are a new request
  field (`hex`), absent for square boards.
- New code that can be tested lives in the covered packages (100%
  statement and branch); `ui/`, `tools/` and `main.py` stay thin.
- macOS runs as its own workflow so its queue delays (the reason it was
  left out of `ci.yml`) never hold up the Linux and Windows checks.

## Phase 1: crash log, macOS, scheduled mutation testing (medium)
- **Crash log.** `game/crashlog.py` formats an uncaught exception
  (time, version, platform, traceback) and appends it to `crash.log`
  next to `stats.json`, keeping the file under a size cap. The UI
  overrides `report_callback_exception` and `main.py` sets
  `sys.excepthook`; the UI shows a short dialog naming the file. A
  windowed Windows build has no console, so these were lost before.
- **macOS.** `.github/workflows/macos.yml` runs the tests and the
  smoke test on `macos-latest` for pull requests, pushes to `main` and
  by hand. The release workflow builds the ad-hoc signed `.app` zip on
  macOS too and attaches it.
- **Mutation testing.** `tools/mutation.py --baseline FILE` fails when a
  module has more survivors than the baseline allows (its equivalent
  mutants). `.github/workflows/mutation.yml` runs it weekly and by hand.

## Phase 2: board codes (small)
- `game/codes.py`: a short text code for a seeded board (level, seed,
  hex) or an editor layout (size, mines, first click), with a check
  character so a mistyped code is refused rather than misread.
- Game > Copy board code puts the current board's code on the
  clipboard; Game > Open board code… plays a pasted one. Choosing the
  board is like opening a save, so the game is recorded as loaded
  (assisted) under the code's mode.

## Phase 3: command-line tool (small to medium)
- `cli/` package (covered): `generate`, `show`, `proof` and `verify`,
  with `--json`. Run as `ms5` (a project script), `python -m cli`, or
  `python main.py` with the command first (the frozen app too, though
  the windowed Windows build has no console to print on).

## Phase 4: expected time (medium)
- `game/expected.py`: a ridge least-squares fit, per mode, of the log
  of the player's unassisted win times against the board's minimum
  clicks, proof steps per tier and proof depth. Each win is compared
  with the fit of the wins before it; from 10 wins on, the win notice
  says "expected 96.0 s, 12% faster". The Records table's Pace column
  is the mean of time over expected for the last 20 wins.
- The summary of a new record keeps the proof counts
  (`steps_t0`…`steps_t3`, `proof_depth`); older records read them as
  unknown and stay out of the fit.

## Phase 5: hex boards, core (large)
- `Grid(hex=True)`: odd rows shifted right by half a cell, six
  neighbors. Solver, checker, enumeration and the Numba kernel only see
  neighbor tuples; the kernel's neighbor table is padded.
- Hex presets per level (fewer mines: six neighbors carry less
  information), mode `hex:<level>`, save and history fields.

## Phase 6: hex boards, UI (large)
- Drawing, hit testing, keyboard cursor and the misclick edge test for
  hexagons; Game > Hex boards starts a hex game at the current level,
  like No chording. Replay, the ghost strip and the proof's run use the
  same drawing. The board editor, patterns, lessons and drills stay
  square.
