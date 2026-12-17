# Changelog

The version is set in `game/version.py`.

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

- Training menu: drills (a 9x9 board that needs one rule many times), a
  nine-rung progression ladder from Beginner to Master, and Recommended
  drill, which picks the drill for your weakest rule. Drills and rungs have their own bests,
  ghost and skill reports, and never touch the statistics.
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
