# Changelog

The version is set in `game/version.py`.

## Unreleased

## 0.4.0 (2026-12-21)

- Hex boards: Game > Hex boards plays every level on hexagons, with
  six neighbors per cell and hex levels of their own (Intermediate 1–2
  Subset steps, Advanced at least 3 on 48 mines, Expert a Region step,
  Master a Global step). Hex games are their own modes ("Expert, hex"),
  outside the main statistics, and keep chording. Board codes, saves,
  autosave, replay, Find the move positions, the misclick check and
  `ms5 generate --hex` handle them. Square boards generate exactly as
  before.
- Expected time: once a mode has 10 unassisted wins, a win's notice
  says how long the board should have taken you, from your earlier
  wins (a fit of their times against each board's minimum clicks,
  proof steps per tier and proof depth), and how much faster or slower
  you were. The Records table in Statistics gains a Pace column: your
  last 20 wins' times over their expected times. Games recorded from
  now on keep their board's proof counts; older wins are left out of
  the fit.
- A command-line tool: `ms5 generate`, `show`, `proof` and `verify`
  (also `python -m cli`, or `python main.py` with the command) print a
  level's board and its code, the board a code names with its
  difficulty, its proof in plain language, or check a code's or a
  save's proof with the independent checker. `--json` prints JSON.
- Board codes: Game > Board code… shows the board's code (such as
  `MS5-0400-0018-33SN-EB03-TGXD-0WC3`) with a Copy button, and plays a
  pasted one from its first click. Level boards, drills, rungs and
  boards from the editor all have codes; a mistyped code is refused. A
  game chosen by code counts as assisted, like an opened save, and an
  editor board's code is saved among your boards (under a numbered
  name if another board has its name).
- Errors are no longer lost: an error the app does not handle is
  written to `crash.log` next to `stats.json` (time, version, platform
  and traceback; the file stays under 256 KB), and the first one in a
  run is shown in a dialog naming the file. A windowed Windows build
  has no console, so these errors used to vanish.
- Releases include a macOS zip (`Minesweeper.app`, Apple Silicon,
  ad-hoc signed) beside the Windows one, and the tests and the UI smoke
  test run on macOS for every pull request, in a workflow of their own.
- Mutation testing runs weekly on GitHub and fails when a module has
  more surviving mutants than its known equivalent ones
  (`tools/mutation_baseline.json`).
- Replay analysis explains every provable move step by step: each
  deduction of its proof with its rule and lesson, the common pattern
  (1-1, 1-2, ...) when two side-by-side clues make one, and clues that
  count for less because some of their mines are known. A guess with a
  safe alternative gets the same account for that alternative. The
  text scrolls.
- The replay window has a dark title bar on Windows, like the others.
- The main window has one look on every platform: dark Restart, Undo
  and Pause buttons (also on macOS), the explanation panel in the
  normal proportional font, and, on Windows, the custom menu bar in the
  same button style. On Linux the menus take the dark colors too.
- Proof, This sitting, Skill ratings, This week, Why not?, Preferences
  and Statistics share the main window's look: dark buttons, check
  boxes and drop-down lists on every platform, headed sections, the
  same spacing, and a Close button at the bottom right. Escape closes
  each of them (in Preferences, while a key is being changed, Escape
  still cancels the change). Drop-down lists show display names
  ("Beginner", not "beginner"). Preferences is shorter.
- Replay analysis, the board editor, Charts and the proof graph share
  that look too: dark buttons, check boxes, radio buttons, drop-down
  lists, fields, sliders and scroll bars, a Close button at the bottom
  right, and Escape to close. Replay's toggles are on a row of their
  own, and its text is in the proportional font. The editor groups its
  controls under Size and Saved boards, and Play is its main button.
  Chart axes use the caption color.
- The training windows join them: Find the move, Flash quiz, Review,
  Lesson puzzles, Lessons, Probability training and Calibration have
  the dark controls, a Close button at the bottom right and Escape to
  close. The quiz and probability training pick their level by display
  name. Probability training's slider is a dark slider with the
  estimate shown beside it, and Calibration… sits by Close. Lessons
  shows its titles as headings and its list in the proportional font.
- The board and chart colors match the rest of the palette: hint
  highlights, replay verdicts, the thinking-time heatmap, chart lines,
  proof graph tiers and the mine-chance numbers use the same muted
  blue, green, amber, red and yellow instead of bright ones. Flag check
  warnings are orange, so they no longer look like a mine highlight.
  The heatmap is darker, so the numbers on it stay readable.
- Fixed the 0.3.0 known issue: the UI smoke test sends the right click
  as button 2 on macOS, so it passes there again.

## 0.3.0 (2026-12-17)

Learning, analysis and comfort features. Saves, the game history and
statistics from 0.2.0 still load; games recorded before this version
show unknown for the new per-game fields (minimum clicks, efficiency).

Puzzles and training

- Training > Find the move...: positions from your own games where you
  guessed although a safe cell could be proven.
- Training > Flash quiz...: click every cell a position proves safe
  within 30 seconds.
- Training > Probability training...: estimate an undecided cell's mine
  chance, then see the exact value; a calibration chart compares your
  estimates with the truth.
- Training > Review due puzzles...: missed puzzles come back after 1, 2,
  4, 8 and 16 days.
- Training > Lessons...: one lesson per deduction rule, with a pattern
  library (1-1, 1-2, 1-2-1, 1-2-2-1, wall and corner cases and others),
  puzzles from fresh boards and the rule's drill.
- Training > This week...: a weekly plan from your two lowest skill
  ratings, the reviews due and a level goal.
- Puzzle attempts go to their own log, `practice.jsonl`, next to the
  history; they never touch the statistics, bests or the ladder.

Analysis

- Assist > Why not?... (W): why a hidden cell cannot be decided yet,
  with two layouts that both fit. Assisted during play, free after the
  game, in replay and in puzzles.
- Minimum clicks for a board and your efficiency, in the win notice,
  Statistics and replay.
- Replay: a thinking-time heatmap, and the proof's run beside yours.
- Skill ratings per deduction rule in Statistics, with a rating chart.
- Records per mode: fewest clicks, best efficiency and the longest run
  of wins without flags.

Play and comfort

- Pause (F3, the status bar's Pause button or Game > Pause) hides the
  board and stops the clock; Preferences can pause when the window
  loses focus or is minimized.
- Autosave after each move, on pause and on quit; the next start offers
  to resume the game. Declining records it as abandoned.
- Game > Preferences...: rebind every keyboard action, and mouse options
  (open on release, two-button chord, swapped buttons, right-click
  cycle). Bindings, zoom, the View toggles and the pause option are kept
  in `settings.json`.
- Safe marks and notes: middle click or M cycles a cell through a safe
  mark and a note. They are a scratchpad: replay leaves them out.
- View > Effective numbers: each number minus its adjacent flags.
- Assist > Warn on wrong flags: flags the opened numbers contradict are
  outlined at once.
- Before an assist first marks a game as assisted, a question asks
  whether to use it; Preferences can turn the question off.
- Misclick check: a losing click near the edge of a proven-safe
  neighbor, or very soon after the previous move, asks whether it was a
  misclick. The loss still counts, but a misclick's losing move is not
  judged as a missed deduction, and Statistics counts misclicks per
  mode.
- Game > Board editor...: place mines and the first click, check that
  the board is no-guess and the highest rule it needs, see where the
  solver stops, save it to `boards.json` and play it as a custom game
  with its own bests, charts and records.
- Game > No chording: level games without chords, recorded as their own
  mode.

Known issue, to be fixed in the next version

- On macOS, the UI smoke test (`python tools/ci.py smoke`) fails the
  check "right click and Ctrl-click flag and unflag". The test sends
  button 3 as the right click, but since the middle-button mark Tk on
  macOS maps button 3 to the middle click and button 2 to the right
  click. The app is not affected; the test must pick the button by
  platform. Linux CI passes.

## 0.2.0 (2026-12-16)

Practice and progress features. Saves made with 0.1.0 and its
`stats.json` are dropped, with no migration: they no longer load, and
statistics start again from your new games.

History and statistics

- Game history: every counted game (won, lost or abandoned) is stored
  with its timed moves in a compressed, self-pruning history. Statistics,
  best times and streaks are now derived from it.
- Per-game metrics (efficiency, pace, accuracy) are stored with each
  game.
- Goals (win streak, best time under N seconds, N wins) with progress in
  the Statistics window.
- Game > Export history... writes the history as CSV.
- Game > Charts...: win rate, times with the best so far, streaks, miss
  rate per rule and split times, for one level, drill or rung, over all
  games, the last 100 or the last 20.

Practice assists

- Hint ladder: pressing Hint again gives the region, then the rule, then
  the full explanation. Each level counts as its own assist.
- Practice toggle "Confirm risky clicks" in the Assist menu: asks before
  opening a cell the visible clues do not prove safe.

Skills and bests

- Skill analysis: each recorded game is judged in the background, per
  proof rule (moves found, chances missed, thinking time). The weakest
  rule is worked out from your unassisted games.
- Game > Sitting summary...: the games of this sitting, per mode and per
  rule. It is also shown once when you quit.
- Personal bests with split times (25%, 50% and 75% of safe cells open):
  a win's notice compares them with your previous best.
- View > Ghost of best run (off by default): a strip showing your
  progress against your best run at the same time.

Training

- Training menu: drills (9x9 boards built around one rule), a nine-rung
  progression ladder from Beginner to Master, and Recommended drill,
  which picks the drill for your weakest rule. Drills and rungs have
  their own bests, ghost and skill reports, and never touch the
  statistics.
- Difficulty can require a number of steps by one rule (a focus rule),
  the basis for drills; saves keep the focus rule.

## 0.1.0 (2026-12-16)

First tagged build.

- No-guess Minesweeper: every board comes with a verified proof that it
  can be solved by logic alone, at five difficulty levels.
- Hints, auto-solving, probabilities, and proof list and graph views.
- Replay analysis of finished games, and undo of a losing click for
  practice.
- Saved games, statistics and best times; keyboard play and zoom.
- Standalone Windows app (not code-signed). macOS apps are built locally.
