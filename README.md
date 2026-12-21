# Minesweeper 5.0

A no-guess Minesweeper. Every board can be solved from the first click
by pure deduction, and ships with a proof: an ordered list of
deductions that an independent checker verifies against the board
before you see it.

Five levels (Beginner to Master) differ in the reasoning they require,
from single clues up to the global mine count. Hints explain each
deduction in plain language, and an optional overlay shows the exact
mine probability of every hidden cell.

## Requirements

- Python 3.14 with Tk. On macOS with Homebrew:

  ```bash
  brew install python@3.14 python-tk@3.14
  ```

## Setup

```bash
python3.14 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -e ".[dev]"
```

`pip install -r requirements.txt` does the same; `pyproject.toml` lists
the dependencies.

## Run

```bash
python main.py
```

| Action | Control |
|---|---|
| Open a cell | Left click |
| Flag a cell | Right click, or Ctrl-click |
| Open a number's unflagged neighbors (chord) | Left click the number; with the two-button chord option, press both buttons |
| Mark a cell as safe ("I think this is safe", a red-ish inset border; no flag, no counter change, no assist), or put a note on it (a blue-ish inset border that means whatever you like) | Middle click, or M on the cursor cell: hidden, mark, note, hidden. Or turn on Preferences > Mouse > Right-click cycles through a safe mark: right click then goes hidden, flag, mark, hidden. Opening a cell clears its mark or note; a chord opens a marked or noted neighbor. Marks and notes are a scratchpad: replay leaves them out and does not judge them |
| Mouse options (open on release, two-button chord, swapped buttons for left-handed play, right-click cycle) | Game > Preferences… |
| New game (same level, drill, rung or custom board) | F2, or the Game menu for any level; after a loss, the Restart button at the top |
| Board editor: choose the size, place mines and choose the first click. As you edit it checks whether the board is no-guess and names the highest rule it needs; if it is not, the cells where the solver stops are outlined and the cells it never reaches are shaded. Proof… lists the solver's steps (choosing one outlines it), Save keeps the board in `boards.json` next to `stats.json`, and Play saves it and plays it as a custom game. A custom game starts at its first click (outlined green) and is recorded as its own mode, with its own bests and charts, outside the main statistics | Game > Board editor…: left click places or removes a mine, right click (or Ctrl-click) chooses the first click |
| Misclick check: a losing click near a cell's edge, next to a cell the open numbers prove safe, or within 0.15 s of your previous move, asks whether it was a misclick. The loss counts either way; a misclick is kept with the game, its losing move is not judged as a missed deduction (skill report, ratings, Find the move), and Statistics counts misclicks per mode. Not an assist | Automatic, after the losing click |
| Undo the losing move, to practice (after a loss) | The Undo button at the top, or Cmd+Z / Ctrl+Z. The loss still counts; nothing more from that game is recorded |
| Board codes: a short text naming the board (`MS5-…`) to copy and share; pasting one plays the same board from its first click (outlined). A level's code is 24 characters; a board from the editor carries its name and every mine. A board chosen by code counts as assisted, like an opened save; an editor board's code is saved among your boards and played as a custom game | Game > Board code… |
| Save / open a game (`.ms5.json`) | Cmd+S / Cmd+O on macOS, Ctrl+S / Ctrl+O elsewhere |
| Pause (the board is hidden and the clock stops; not an assist) | F3 or the Pause key, the status bar's Pause button, or Game > Pause; click the board or press the key again to resume. Preferences > Pause can also pause when the window loses focus or is minimized |
| Autosave (after each move, on pause and on quit, to `autosave.json` next to `stats.json`) | Automatic. The next start offers to resume the game; declining records it as abandoned. Levels, drills, rungs and custom boards are all saved |
| Change any keyboard shortcut | Game > Preferences… (also the app menu's Preferences on macOS): click an action, press the new key. A key another action uses, or a reserved one (Esc, Ctrl/Cmd+Q, Alt+F4, Alt+Tab), is refused; Reset restores the defaults. The settings file, `settings.json`, is next to `stats.json` and also keeps your zoom and the ghost toggle |
| Probability overlay | P |
| Hint (press again for more: region, then rule, then the full explanation; any move starts over) | H |
| Ask before an assist marks the game as assisted (a hint, Why not?, auto step or play, the proof or proof graph, the probability overlay, or turning on either check below, during a game not yet assisted). Assisted games are counted apart and set no best time, record or skill rating | A Yes/No question before the assist, on by default; Game > Preferences… > Assists turns it off |
| Warn on wrong flags (a flag the opened numbers prove safe, and a number with more flags around it than its value, are outlined in red) | Assist > Warn on wrong flags (off by default, not saved). The game counts as assisted while it is on |
| Ask before risky clicks (practice) | Assist > Confirm risky clicks (off by default): a click not proven safe by the opened cells asks first. The game counts as assisted |
| Auto step / auto play | A / Shift+A |
| Why not? Why a hidden cell cannot be decided yet, with two layouts that both fit (one with a mine there, one without); a decided cell is explained like a hint. During play it counts as assisted; after the game, in replay and in graded puzzles it is free | Assist > Why not?… or W, then click a cell; the Why not? button in replay and puzzles |
| Step-by-step proof | Assist > Show proof… |
| Replay analysis (after the game ends). Each provable move, and each safe move a guess missed, is explained step by step: every deduction in its proof, the rule and its lesson, the common pattern (1-1, 1-2 and so on) and the clues that count for less because some of their mines are known | Assist > Replay analysis…; ←/→, Home/End to step, Space to play. The end of the replay compares your clicks with the minimum |
| Thinking-time heatmap in replay (each opened cell shaded by the pause before the move that opened it) | The Thinking time checkbox in the replay window |
| The proof's run beside yours in replay (a second, smaller board plays the published proof's order, level with your open cells, and lists the regions you opened much earlier or later) | The Proof's run checkbox in the replay window |
| Proof as a dependency graph (click a step to show it) | Assist > Proof graph…, or Show as graph in the proof window |
| Keyboard cursor | Arrow keys (the first press shows it; moving the mouse hides it) |
| Open or chord the cursor cell | Space or Enter |
| Flag the cursor cell | F |
| Mark the cursor cell as safe | M |
| Zoom in / out / actual size (saved) | Cmd/Ctrl + `+` / `-` / `0`, or the View menu |
| Effective numbers (each opened number shows its clue minus its adjacent flags; marks do not count; a negative result shows in a warning color) | View > Effective numbers (off by default, saved; not an assist) |
| Race your best run (a progress strip with a ghost marker for the best run at the same time) | View > Ghost of best run (off by default, saved; not an assist) |
| Statistics and best times | Game > Statistics… (assisted games are counted separately). A win shows its 25/50/75% split times against your previous best, and the window lists the best's splits. A win also shows the minimum clicks for the board and your efficiency (that minimum over your clicks; above 100% when chords saved clicks), and the window averages it per level |
| What you found, missed and how fast, per deduction rule, since the app started | Game > Sitting summary… (also shown once when you quit) |
| Win rate, times, streaks, missed deductions per rule and split times over time, per mode and range | Game > Charts… |
| This week: a plan built each Monday from your two lowest skill ratings and the puzzles due for review: win two drills of each rule, pass its lesson (or solve three more of its puzzles), review what came due, and a level goal (three wins at the hardest level you have won, or one win a level up once you have won half of at least ten recent games there). Progress follows your games and puzzles; each task has a button that starts it | Training > This week… |
| Records per mode beyond time: fewest clicks, best efficiency and the longest run of wins without flags (with the run you are on), and your pace. Beating a record is told in the panel | Game > Statistics… |
| Hex boards: every level on a board of hexagons (six neighbors; odd rows shifted half a cell). Fewer deductions past Zero and Full turn up with six neighbors, so the hex levels have their own floors: Intermediate needs 1–2 Subset steps, Advanced at least 3 (48 mines on 16 by 16), Expert a Region step and Master a Global step. Hex games are recorded as their own modes ("Beginner, hex"), with bests, charts and records, outside the main statistics; they keep chording, so No chording turns off. Codes, saves, replay and the misclick check work on them; drills, lessons, the ladder and the board editor stay square | Game > Hex boards (starts a game at the current level) |
| Expected time: after 10 unassisted wins in a mode, each win is told how long the board should have taken you ("expected 96.0 s, 12% faster"), from a fit of your earlier wins' times against their boards (minimum clicks, proof steps per tier and the proof's depth). Pace in the Records table is your last 20 wins' times over their expected times; under 100% is faster than your history predicts | Automatic, in the win notice and Game > Statistics… |
| No chording: level games refuse chords and are recorded as their own mode (such as "Beginner, no chording"), with their own bests, charts and records, outside the main statistics. Drills, the ladder and custom boards are not affected | Game > No chording (starts a game at the current level) |
| Skill ratings: a rating per deduction rule that rises and falls with how many of its deductions you find, games that needed the rule more counting more (1500 is half found, about 1900 is nine in ten). Rating chart… plots them over your games | Game > Statistics… |
| Lessons: one per deduction rule, from Zero to Global. Each has a short text, its patterns from the library (1-1, 1-2, 1-2-1, 1-2-2-1, wall and corner cases and others; work each out, then Show answer), puzzles from fresh boards (find every cell the lesson's rules prove; the Full lesson asks for the mines), and the rule's drill to finish. Five different puzzles solved pass a lesson | Training > Lessons… |
| Drills: small boards that need one deduction rule | Training > Zero drill … Global drill; F2 deals another |
| The drill for the rule you miss most | Training > Recommended drill |
| The ladder (nine graded rungs from Beginner to Master: a win moves you up, two losses in a row move you down) | Training > Climb the ladder; F2 plays your current rung |
| Find the move: positions from your own games where you guessed although a safe cell could be proven; click a provably safe cell | Training > Find the move… |
| Flash quiz: a position partway through a fresh board; click every cell the open numbers prove safe within 30 seconds, then Done | Training > Flash quiz… (choose the level in the window) |
| Probability training: a position partway through a fresh board and one cell the open numbers cannot decide; set your estimate of its mine chance, then see the exact value and every hidden cell's chance. Calibration charts your estimates against the truth | Training > Probability training… (choose the level in the window) |
| Review: puzzles you missed (find the move or the quiz) come back after 1, 2, 4, 8 and 16 days; answering right moves one up, wrong sends it back to the start, and a right answer at the end retires it. The window says when the next one is due | Training > Review due puzzles… |

The keys above are the defaults; Preferences changes them.

If something goes wrong, the error is written to `crash.log` next to
`stats.json`; the app says so the first time in a run.

On Windows the menu bar and title bars are dark to match the board;
macOS and Linux use the native menus.

## Command line

The same boards without the window. `ms5` is installed with the
project; `python -m cli` and `python main.py` take the same commands.

```bash
ms5 generate expert --seed 42 --click 1,1   # a level's board and its code
ms5 generate master --hex                   # the same on hexagons
ms5 show MS5-0400-0018-33SN-EB03-TGXD-0WC3  # the board a code names
ms5 proof MS5-0400-0018-33SN-EB03-TGXD-0WC3 # its proof, step by step
ms5 verify game.ms5.json                    # check a save's or a code's proof
```

Each command takes `--json` (except `verify`, which exits 1 when the
check fails). Cells are named by 1-based column and row, as in the app.

## Download / build

Changes per version are in [CHANGELOG.md](CHANGELOG.md).

Tagged versions (`v*`) publish standalone apps on the repository's
Releases page, which need no Python install: a Windows zip with
`Minesweeper.exe` and a macOS zip with `Minesweeper.app` (Apple Silicon).
Neither is signed with a developer certificate: Windows SmartScreen may
warn, and the macOS app is ad-hoc signed, so right-click it and choose
**Open** the first time. The first launch
takes a few seconds longer while the solver kernels compile; later
launches reuse the cache.

To build one yourself:

```bash
pip install -e ".[build]"
```

```bash
python packaging/build.py --check
```

`--check` runs the built app's `--self-test` twice; on a fresh machine
the first run also compiles the kernels. Each run generates and verifies an Expert board
without a window, both in the app's process and on a worker pool, and
checks that the two boards are the same. On macOS, build outside folders synced by
iCloud Drive (e.g. `--dist /tmp/msdist`), since iCloud adds file
attributes that break the app's signature.

## Development

Run the full CI sequence (docstring audit, `ruff format --check`,
`ruff check`, `mypy --strict`, `pytest` with 100% statement and branch
coverage, and the Numba kernel's coverage):

```bash
python tools/ci.py
```

Or one stage at a time: `lint`, `types`, `tests`, `kernel`, `smoke` (the
scripted UI smoke test; a window appears briefly) or `warm` (compile the
Numba kernels). Extra arguments go to pytest:

```bash
python tools/ci.py tests -k golden
```

`tools/ci.py` is the only place the steps are defined: on GitHub Actions
each parallel job (lint, type checking, tests on Linux and Windows, the
kernel coverage run, and the UI smoke test on Linux and Windows) runs one
of its stages. Tests run in parallel with work stealing
(`pytest -n auto --dist worksteal`).

Board generation uses Numba-compiled scoring and, in the app, up to 4
worker processes for its reseed attempts. Results are identical to
single-process generation. The first run compiles the kernels (a few
seconds); later runs load them from Numba's cache.

Benchmark generation across levels and seeds:

```bash
python tools/benchmark.py --seeds 100 --out docs/benchmarks.md
```

## Layout

| Package | Purpose |
|---|---|
| `board/` | Grid geometry, mine layout, clues, opening policies |
| `solver/` | Constraints, deduction rules (tiers T0–T3), enumeration, probabilities, proof types |
| `proof/` | Independent proof checker and proof hashing |
| `generator/` | Solver-guided board generation and difficulty presets |
| `analysis/` | Metrics, proof graph, plain-language explanations |
| `game/` | Pure game rules, hints, auto-solver, save/load |
| `ui/` | Tkinter front end |
| `analytics/` | Benchmarks |
| `cli/` | Command-line tool |
| `tools/` | CI runner, docstring audit, benchmark script |

Design, roadmap and status: [overall_plan.md](overall_plan.md).
