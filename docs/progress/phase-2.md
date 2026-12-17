# Phase 2: skill analysis

Status: in progress
Updated: 2026-12-16
Branch / worktree: feature/skills at .claude/worktrees/skills

## Done
- (none yet)

## Current step
1. `game/skills.py`: per-game `SkillReport` (per-rule found, missed and
   thinking time; guesses, blind guesses, unknown), JSON form, totals and
   the weakest rule; `SkillTracker` background worker; `Sitting` summary.

## Next
2. `HistoryStore.set_analysis`, `StatsRecorder.listeners`; `Session` owns
   a `SkillTracker` (backlog on start, closed with the session).
3. UI: "Sitting summary…" in the Game menu, shown once on quit; the app's
   tick polls the tracker. Smoke steps.
4. Docs (`overall_plan.md`, `README.md`), CI and smoke.

## Decisions
- A move counts for a rule when it is forced: the rule is the hardest
  among the first solver steps that prove each of its targets safe.
  A guess with a safe alternative is a miss for the alternative's rule
  (the replay's suggestion, the easiest available deduction).
- Thinking time is the gap since the previous move. Auto steps and the
  opening are not judged.
- Results are written to the history on the main thread (the worker
  only reads), so appends and rewrites never race.
- Totals and the weakest rule use unassisted games only.

## Open questions
- None.

## Last CI
Not run yet.
