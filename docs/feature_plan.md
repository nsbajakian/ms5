# Plan: 22 learning, analysis and comfort features for ms5 (v0.3.0)

The features are numbered as in the idea list: 14, 17–24, 26–31, 37, 40,
41, 43 and 46–48. The previous plan (v0.2.0) is in the git history; its
decisions are in `overall_plan.md`.

## Decided
- Generation does not change, so the golden boards and proofs stay as
  they are. The save format only gains a second request kind, for boards
  from the editor (a layout in place of a seed), so existing golden saves
  stay valid.
- The game history still describes whole games only. Attempts at
  positions (quiz, find the move, probability training, lessons,
  reviews) go to their own append-only log, `practice.jsonl`, next to
  the history (so `MS5_STATS` moves it too). It rolls and compresses the
  same way.
- Practice positions and puzzles never touch the statistics, bests or
  the ladder.
- Settings get one versioned file, `settings.json`, next to the history:
  key and mouse bindings, zoom, the View toggles and the pause options.
- Autosave writes the normal save inside a wrapper that also holds the
  record's identity and the assists used, so a resumed game is the same
  game: it is not marked as loaded and is recorded once, when it ends.
- Board editor games and no-chord games are modes of their own
  (`custom:<name>`, `nochord:<level>`), with bests, charts and records,
  outside the main statistics.
- Existing history stays. New fields in the per-game summary (minimum
  clicks, efficiency) and in the skill report are read as unknown when
  an older record lacks them; there is no other migration code.
- Assisted: the flag warning (28), and "Why not?" and counterexamples
  (23, 24) during play. Those two are free after the game ends and in
  puzzles. Not assisted: effective numbers (26), safe marks (27) and
  pause (47), since the board is hidden while paused.

## How the work runs
- This session runs on Opus 5.5 at high effort. It does the Opus phases,
  writes the interfaces the Sonnet phases build against, and reviews and
  integrates their branches.
- Sonnet phases run as Sonnet 5.5 subagents, each in its own worktree and
  on its own branch, at the same time as the Opus phase of their wave.
- Branches merge into the integration branch `feature/learning`. I'll ask
  before merging that into `main` and before every push.
- After each merge this session runs CI and the smoke test itself.
- Progress files follow `docs/progress/README.md`, as before.
- Sizes are rough: small is under about 30 tool calls, medium about
  30–80, large more.

## Effort levels
The session doing a phase should run at the level given here; set it
before starting the phase. In a wave, the wave's level is the highest
of its phases.
- **Wave A: high.** Phase 1 high; Phase 2 high; Phase 3 medium. Done.
- **Wave B: high.** Phase 4 high; Phase 5 high; Phase 6 medium. Done.
- **Wave C: high.** Phase 7 high; Phase 8 medium; Phase 9 high. Done.
- **Wave D: high.** Done.
  - Phase 10, skill rating and weekly plan: high. The rating's design
    and its folding from the history need care.
  - Phase 11, board editor: high. It touches the save format (a layout
    in place of a seed), which the golden tests pin.
  - Phase 12, records and no-chord: medium. It follows patterns the
    statistics and modes already have.
- **Phase 13, release v0.3.0: medium.**
- Small fixes between phases (such as a control change): medium.

## Status (2026-12-17)
- Waves A and B (Phases 1 to 6), Wave C (Phases 7 to 9) and Wave D
  (Phases 10 to 12) are merged into `feature/learning`; CI and smoke
  pass there.
- Phase 13 (release v0.3.0) is done on `feature/phase-13` and merged
  into `feature/learning`: version 0.3.0, the CHANGELOG section, and
  README rows for pause and autosave. Merging into `main` and pushing
  the tag wait for the user's go-ahead.
- Added before the release, on the user's request: a question before
  an assist first marks a game as assisted (Preferences > Assists
  turns it off), and the misclick check. A losing click near the edge
  of a proven-safe neighbor (within a quarter of the cell) or within
  0.15 s of the previous move asks whether it was a misclick; the
  loss is recorded after the answer, with `misclick` on the record
  when yes. The skill analysis and Find the move then leave out the
  losing move. It is not an assist, and the Records table counts
  misclicks per mode.
- No subagents for now (usage limit): this session does Waves C and D
  directly, one phase at a time, on its own branch per phase.
- Phase 5: the Review menu entry has a fixed label (the menu bar cannot
  relabel entries), so it shows no due count.
- Phase 7 (pause and autosave) is done on `feature/phase-7` and merged
  into `feature/learning`. Choices made there:
  - Pause is F3 (or the Pause key), the status bar's Pause button and
    Game > Pause. Clicking the covered board resumes. One option,
    Preferences > Pause, covers both losing the focus to another app
    and minimizing; the app's own dialogs do not pause.
  - The autosave is `autosave.json` next to the statistics. It is
    written after each move, on pause and on quit, and removed once the
    game is recorded. Practice after an undone loss is not autosaved,
    since that game was already recorded.
  - A resumed game whose board no longer verifies is recorded as
    abandoned, as if the offer had been declined.
- Phase 8 (probability training) is done on `feature/phase-8` and
  merged into `feature/learning`. Choices made there:
  - Training > Probability training… deals from fresh boards of a level
    chosen in the window, like the quiz. The exact chance is computed
    after the solver decides what it can, so Expert and Master positions
    stay within the probability engine's region cap.
  - Within 10 points of the truth counts as correct in the practice
    log. Probability attempts are not put on the review schedule.
  - The calibration chart opens from the window's Calibration button,
    not from the history's charts window, since it reads the practice
    log. Both draw through `ui/chart_canvas.py`.
- Phase 9 (pattern library and lessons) is done on `feature/phase-9`
  and merged into `feature/learning`. Choices made there:
  - Patterns are rows of symbols with walls at the board's edges; the
    marked conclusion is what the pattern teaches, and the solver may
    decide more beside it.
  - One window, Training > Lessons…, holds both the lessons and the
    library: each pattern belongs to its rule's lesson.
  - Lesson puzzles come from fresh drill boards and must need exactly
    the lesson's rule. The Full lesson asks for the mines, since safe
    cells at the lowest tier always come from Zero.
  - Five different puzzles solved pass a lesson. The drill is offered
    at the end; its result is not part of the lesson's progress, which
    comes from the attempts log only. Lesson attempts are not reviewed.

- Phase 10 (skill rating and weekly plan) is done on `feature/phase-10`
  and merged into `feature/learning`. Choices made there:
  - The rating is Elo-like, one per rule, starting at 1500 (half
    found). Each unassisted game with a skill report, of any mode, is a
    match against the rule: the score is the share of its chances found
    (found plus missed are what the board needed), and the step is
    weighted by chances / (chances + 10). Shown in Statistics (rating,
    change over the last 10 games, games, share found) with a Rating
    chart… button; the chart is `ChartKind.RATINGS`, outside the
    per-mode charts window, since it spans every mode.
  - The weekly plan is built from what was known on Monday at midnight
    (local time), so it stays fixed all week. Focus: the two lowest
    ratings below 2100, then rules not met yet. Tasks: 2 drill wins per
    focus rule, its lesson (or 3 more lesson puzzles once passed), the
    reviews due at the week's start (capped at 10, none if none), and a
    level goal (3 wins at the hardest level won, or 1 win a level up
    after half of at least 10 recent games won).
  - Training > This week… is the first Training entry; each task's
    button starts it.

- Phase 11 (board editor) is done on `feature/phase-11` and merged into
  `feature/learning`. Choices made there:
  - Game > Board editor…: left click toggles a mine, right click (or
    Ctrl-click) chooses the first click. Sides are 2 to 50 cells. Every
    change is checked on a background thread with the Python `Solver`
    at every tier; a no-guess board's proof passes the `ProofChecker`
    (the first click is an opening when its clue is 0, a plain safe
    cell otherwise). The highest rule is the highest tier in the proof,
    then the later rule in `Rule`.
  - The canvas shows every number and every mine (as a dot). A board
    that needs a guess outlines the undecided cells beside the solver's
    opened cells and shades the safe cells it never reached. Proof…
    lists the steps found, and choosing one outlines it.
  - Boards are saved by name in `boards.json` beside the statistics;
    a different layout under a taken name asks first. Play saves the
    board too, so `custom:<name>` always names one saved layout.
  - A custom game opens only at its first click (outlined green until
    then); New Game plays it again. Its saves hold a layout request
    (`layout` and `name` in place of `seed` and `difficulty`), so
    existing saves and the golden tests are unchanged. A loaded custom
    save is recorded under its mode, as assisted.
  - Custom games count toward the skill ratings, as every mode does.
  - The smoke test's probability-training step now presses Next when a
    deal comes back empty (about one Beginner board in ten has no
    undecided cell at the points tried); that check failed at random
    before.

- Phase 12 (records and no-chord) is done on `feature/phase-12` and
  merged into `feature/learning`. Choices made there:
  - Records come from unassisted games of every mode (`RecordBook` in
    `game/mode_records.py`, kept like the bests): fewest clicks of a
    win, best efficiency of a win, and the longest run of wins without
    a flag placed, shown with the current run. Any other unassisted
    game ends the run. A win whose summary is unknown sets no click
    record and ends the run.
  - Statistics has a Records table, one row per mode with an
    unassisted game (levels, then levels without chording, then the
    rest as first played), with won/played and the best time too, so
    the modes outside the main statistics have their numbers there.
  - Beating an earlier record is told in the panel; the first record
    of a mode is not news (the best time has its own notice).
  - Game > No chording is a check that starts a game at the current
    level, as choosing a level does. It applies to level games only:
    drills, rungs and custom boards keep chording. A refused chord says
    why in the panel. The option is not saved between runs; a loaded
    level game follows it, and a resumed autosave sets it from the
    game's mode. The window title names the mode ("Beginner, no
    chording").

## Wave A (in parallel)
- **Phase 1, positions and puzzles, by me (large).** These are the base
  for Phases 5, 8 and 9.
  - `game/positions.py`: a position (board, opened cells, flags) taken
    from a recorded game at a move, or from a generated board at a step
    of its proof. Each position knows the cells it proves safe or mines.
  - `game/practice_log.py`: the attempts log.
  - A shared puzzle window: a small board that takes clicks, grades
    them and explains the answer with the existing explanations.
  - **21, find the move:** puzzles from your own missed chances. The
    replay analysis runs in the background over the newest full records
    to find them, so the skill report's format stays as it is.
  - **19, flash quiz:** a position from a fresh board of a chosen level.
    You click every cell it proves safe before the timer runs out
    (30 s by default). Scored on cells found, missed and wrong, and time.
- **Phase 2, settings and controls, by a Sonnet subagent (high, medium).**
  - `game/settings.py` (the settings file) and a Preferences window.
  - **46:** rebind every keyboard action, with conflicts refused. Mouse
    options: open on release, two-button chord, swapped buttons. Zoom
    and the View toggles persist.
- **Phase 3, replay additions, by a Sonnet subagent (medium, medium).**
  - **31:** the minimum number of clicks a board needs (each opening
    counts one, plus each number not next to an opening). Efficiency is
    that minimum over your clicks. Shown in the win notice, the
    Statistics window and replay, and stored in the summary.
  - **30:** a thinking-time heatmap in replay: each cell is shaded by the
    pause before the move that opened it.
  - **29:** the proof's run beside yours in replay: a second board plays
    the proof's order, kept level with your share of opened cells, and
    lists where the orders differ.

## Wave B (in parallel)
- **Phase 4, "Why not?" and counterexamples, by me (large).**
  - `solver/witness.py`: finds two layouts that fit everything visible
    and the mine count, one with the cell a mine and one with it safe.
    It is tested against the brute-force oracle with Hypothesis.
  - **23:** click a hidden cell to see why it can't be decided yet. If it
    can be decided, you're told so (this is a hint).
  - **24:** the two layouts as small boards beside the main one.
  - Both work during play (assisted), after the game, in replay and in
    puzzles.
- **Phase 5, spaced repetition, by a Sonnet subagent (high, medium).**
  - **20:** positions you missed (from Phase 1's puzzles and the quiz)
    come back on a Leitner schedule, folded from the attempts log, so
    there is no state of its own. Training > Review (N due).
- **Phase 6, marks and overlays, by a Sonnet subagent (medium, medium).**
  - **27:** a safe mark, as a third state on right-click or with its own
    key. It is a move in the history, judged in replay like a flag (an
    assumption, or a bad one).
  - **26:** View > Effective numbers: each number minus its adjacent
    flags.
  - **28:** Assist > Warn on wrong flags: a flag the opened numbers
    contradict is marked at once.

## Wave C (in parallel)
- **Phase 7, pause and autosave, by me (medium to large).**
  - **47:** pause (a key and a button) hides the board and stops the game
    clock. Optional auto-pause when the window loses focus or is
    minimized.
  - **48:** autosave after each move and on quit, written atomically.
    On start, offer to resume. Declining records the game as abandoned.
    It works for levels, drills, rungs and custom games.
- **Phase 8, probability training, by a Sonnet subagent (medium, medium).** Done.
  - **22:** a position and a cell that can't be decided. You set your
    estimate of its mine chance with a slider, then see the exact value.
    Scored by the error. A calibration chart (your estimates against
    the truth) uses the charts module.
- **Phase 9, pattern library and tutorial, by a Sonnet subagent (high, large).** Done.
  - **17:** named patterns (1-1, 1-2, 1-2-1, 1-2-2-1, the wall and corner
    cases, and others). Each is a small position, written as data, with
    its conclusion and the rule it needs. Tests check every pattern
    against the solver.
  - **18:** one lesson per rule, from Zero to Global: a short text, the
    patterns for the rule, then puzzles in the Phase 1 window, and the
    rule's drill at the end. Progress comes from the attempts log.

## Wave D (in parallel)
- **Phase 10, skill rating and weekly plan, by me (medium to large).** Done.
  - **40:** a rating per rule, rising and falling with how often you find
    the rule's deductions, weighted by how many the board needed. It is
    folded from the analyzed history, so it needs no state. Shown in
    Statistics and as a chart.
  - **41:** each week, a plan from your two lowest ratings and your due
    reviews: drills, puzzles and a level goal. Progress is folded from
    the history and the attempts log. Training > This week.
- **Phase 11, board editor, by a Sonnet subagent (high, medium to large).** Done.
  - **14:** choose the size, place mines and choose the first click. The
    editor checks whether the board is no-guess and the highest rule it
    needs. If it isn't no-guess, it shows where the solver gets stuck.
    It shows the proof, saves the board with a layout in place of a
    seed, and plays it as a custom game.
- **Phase 12, records and no-chord, by a Sonnet subagent (medium, medium).** Done.
  - **43:** per-mode records beyond time: fewest clicks, best efficiency
    and the longest run of wins without flags. Shown in Statistics.
  - **37:** Game > No chording: chording is off, and the games go to
    their own mode.

## Phase 13: release v0.3.0, by a Sonnet subagent at medium effort
- The version, a `CHANGELOG.md` section, the README controls table, and
  the tag. I'll ask before the push.

## Every phase
- 100% statement and branch coverage, the architecture test and
  docstrings. Decisions live in `game/`; `ui/` only draws and passes
  input on, and the smoke test covers each new window.
- US spelling. `CLAUDE.md` and `overall_plan.md` are updated at each
  wave's end, with a /clear point and the next wave's prompt.
