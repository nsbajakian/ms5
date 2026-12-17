# Plan: five practice and progress features for ms5

## Decided
- Moves get timestamps, and the golden save is regenerated. There is no compatibility code: old saves and the old `stats.json` are dropped.
- Training and drill games never touch the main statistics.
- Game history is the single source of truth. Statistics, bests, goals and charts are all derived from it, so a future feature can compute anything from the full game data.
- History is compressed and pruned by the program itself, using only the standard library.

## How the work runs
- This session runs on Opus 5.5 at high effort. It does the Opus phases, writes the interfaces the Sonnet subagents build against, and reviews and integrates their branches.
- Sonnet phases run as Sonnet subagents, each in its own worktree and on its own branch, at the same time as the Opus work.
- Branches merge into the integration branch `feature/practice`. I'll ask before merging that into main and before every push.
- After each merge, this session runs CI and the smoke test itself.

## Progress files (usage limits can stop any agent at any time)
- Each phase keeps a progress file at `docs/progress/phase-<n>.md` on its branch. I keep one for my own phases too.
- Each file has these sections:
  - Status and last update time.
  - Done steps, with their commit hashes.
  - The current step and how far it got.
  - Next steps, in order.
  - Decisions made, and open questions.
  - The last CI result, verbatim if it failed.
- Agents update the file before starting each step and after finishing it. They commit after each step, as small work-in-progress commits on the branch, so the worktree survives a stop.
- Every agent's prompt starts with "Read your progress file first and continue from it". A stopped agent is resumed by message if it is still alive, otherwise by a fresh subagent on the same worktree.
- I read the progress files across the worktrees to report status to you. Each progress file is deleted when its phase merges, and its decisions move to `overall_plan.md`.

## Status (2026-12-16)
- Waves A and B are done and merged into `feature/practice` (Phases 1, 4, 3a, 2 and 5a); CI and smoke pass. `feature/practice` is not yet merged into `main` or pushed.
- Notes for later phases:
  - `StatsRecorder.start` derives only a `level` mode, so Phase 3b must add a way to pass `Mode(drill|rung, name)`. Bests (`BestBook`, keyed by `Mode.key`) and the skill analysis already handle any mode.
  - `StatsRecorder.listeners` is called with every new `GameRecord`; bests and `SkillTracker.submit` use it.
  - "Recommended" (3b): `game.skills.totals(records)` adds up the stored reports of unassisted games, and `weakest_rule(report)` picks the rule with the highest miss rate.
  - Charts (5b): per-rule results are in each record's `analysis` (`report_of(record)`); split times come from `game.bests`.
  - Goals are owned by `App` (`app.goals`). "Export history…" and "Sitting summary…" are in the Game menu; "Ghost of best run" is in the View menu.
- Next: Wave C (Phase 3b by the Opus session, Phase 5b by a Sonnet subagent).

## Wave A (in parallel)
- **Phase 1, history, by a Sonnet subagent.**
  - New `game/history.py`. Each record is versioned and holds: id, timestamps, mode (level, drill or rung), outcome, which assists were used, the layout and first click, and the timed moves.
  - Storage is an active `history.jsonl` plus closed segments compressed with `lzma` (`history/0001.jsonl.xz`), rolled every 500 games. They are read back transparently.
  - Pruning: the newest 2,000 games and every record-holding run keep their full moves. Older games keep only a compact summary: outcome, times, metrics and per-rule results.
  - `stats.json` becomes a cache rebuilt from the history. Metrics: efficiency, pace and accuracy. Goals: fixed kinds with your own targets. CSV export.
- **Phase 4, practice assist, by a Sonnet subagent.** The hint ladder (region, then rule, then cell) and the safety-check toggle. It records the assist level through an `AssistKind` enum that I define first.
- **Phase 3a, scorer, by me.** `Difficulty` gains a focus rule and a minimum count for it. The Numba scorer counts steps per rule, with parity tests and kernel coverage. The presets stay unchanged.

## Wave B (in parallel)
- **Phase 2, skill analysis, by me.**
  - `game/skills.py` runs `ReplayAnalyzer` per game in the background when the game is recorded.
  - Its per-rule misses and timings are stored in the record, so they survive pruning.
  - Sitting summary: from the menu, and shown once when you quit.
- **Phase 5a, bests, by a Sonnet subagent.** Personal bests with 25, 50 and 75% split times, and the ghost overlay of your best run.

## Wave C (in parallel)
- **Phase 3b, training, by me.**
  - Drills: small boards that need one focus rule.
  - Progression ladder: graded steps between the presets. A win moves you up, two losses in a row move you down.
  - "Recommended" picks the drill for your weakest rule.
- **Phase 5b, charts, by a Sonnet subagent.** A Tk canvas window: win rate, times, streaks and per-rule misses over time.

## Phase 6: release v0.2.0, by a Sonnet subagent at medium effort
- `game/version.py`, a `CHANGELOG.md` section, and the tag. I'll ask before the push.

## Every phase
- 100% statement and branch coverage, the architecture test and docstrings.
- US spelling. `CLAUDE.md` and `overall_plan.md` updated at each wave's end, with a /clear point and the next wave's prompt copied to your clipboard.
