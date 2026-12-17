# Changelog

The version is set in `game/version.py`.

## Unreleased

- Difficulty can require a number of steps by one rule (a focus rule),
  the basis for drills; saves keep the focus rule.
- Hint ladder: pressing Hint again gives the region, then the rule, then
  the full explanation. Each level counts as its own assist.
- Practice toggle "Confirm risky clicks" in the Assist menu: asks before
  opening a cell the visible clues do not prove safe.
- Game history: every counted game is stored with its timed moves in a
  compressed, self-pruning history. Statistics, best times and streaks
  are now derived from it. Saves made before this change, and the old
  statistics file, no longer load.
- Per-game metrics (efficiency, pace, accuracy) are stored with each
  game.
- Goals (win streak, best time under N seconds, N wins) with progress in
  the Statistics window.
- Game menu: Export history as CSV.

## 0.1.0 (2026-12-16)

First tagged build.

- No-guess Minesweeper: every board comes with a verified proof that it
  can be solved by logic alone, at five difficulty levels.
- Hints, auto-solving, probabilities, and proof list and graph views.
- Replay analysis of finished games, and undo of a losing click for
  practice.
- Saved games, statistics and best times; keyboard play and zoom.
- Standalone Windows app (not code-signed). macOS apps are built locally.
