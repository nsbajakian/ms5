
# Minesweeper 5.0 Master Plan (Revision 2)
### No-Guess, Proof-Certified, Fully Featured Minesweeper

---

# About This Revision

Revision 1 of this plan marked M1–M15 complete. A code review on
2026-12-15 found that the delivered library does not meet the plan's
central goals, even though the original suite reported 100% coverage:

- The board generator cannot produce a board of any practical size.
  Realization enumerates every cell of the board (2^(width·height)).
- The no-guess verifier always passes, because nothing ever populates
  the set of unresolved cells.
- Deductions never feed back into the constraints, so multi-step
  reasoning (the heart of a proof) is never found.
- The probability engine treats the global mine count as the frontier
  mine count and ignores off-frontier cells. Real positions yield zero
  models.
- Enumeration is brute force over all variables. Region decomposition
  and the cache are computed but never used for speed.
- The playable prototype (`main.py`) shares no code with the library.

The lesson for testing: coverage measures which lines ran, not whether
their answers were right. Revision 2 requires that every solver,
enumeration and probability result be checked against an independent
brute-force oracle on small inputs (see Testing Strategy).

Revision 2 also replaces two founding assumptions of Revision 1 that do
not hold for Minesweeper (next section). All milestone status is reset;
the new roadmap reuses the parts of the existing code that are correct.

`generator_plan.md` is superseded by this document.

**Implementation status (2026-12-15):** R0–R9 are implemented and every
acceptance criterion is met. Each roadmap milestone below carries a **Status** line, and
[Implementation Deviations](#implementation-deviations) records every
place where the build departed from this plan and why.

---

# Vision

A modern Minesweeper where:

- Every board is solvable without guessing from the first click.
- Every published board ships with a proof: an ordered list of
  deductions that an independent checker verifies against the board.
- The exact global mine count is respected.
- The first click is always safe and, by default, opens an area.
- Difficulty is controlled by the kind of reasoning a board requires,
  not by mine density alone.
- Solver, generator, hints, explanations, probability view and auto-solver
  all share one constraint model and one rule engine.
- Generation is deterministic for a given seed and bounded in time.

---

# Why "Proof First, Then Realize" Does Not Work

Revision 1 proposed: construct an abstract proof (sets of cells with
mine totals), then search for a mine layout that realizes it. This
fails for three structural reasons.

1. **Constraints are not free choices.** A clue is fixed by the mine
   layout: it is the number of mines among the 8 neighbors of a
   revealed cell. An arbitrary system of "these cells hold k mines"
   statements generally has no layout on a grid that produces exactly
   those clues, and nothing else. Finding one is a search over layouts
   that is at least as hard as the original problem.
2. **Proofs depend on what is revealed.** Which constraints exist
   depends on which cells are open. Proving a cell safe opens it,
   which creates a new clue, and zeros cascade. A proof is therefore
   bound to a specific layout. It cannot come before the layout.
3. **Realization cost.** Any realizer that treats cells as free
   variables faces 2^(cells) layouts. Pruning helps only once real
   clue geometry is known, which brings us back to point 1.

## Replacement: Solver-Guided Construction

The board and its proof are built together:

```text
Seeded layout (first-click area protected)
    ->
Solve from the first click with the allowed rule tiers
    -> solved: emit the proof
    -> stuck:  apply a local, mine-count-preserving repair, re-solve
    ->
Independent proof check
    ->
Publish board + proof + metrics
```

This keeps what Revision 1 actually cared about:

- The proof is still the product: no board is published without a
  proof that verifies independently.
- No blind "generate and hope" loop. The solver tells the generator
  exactly where it is stuck, and repairs target that spot.
- Mine count is exact and the first click is safe by construction.

What it changes, stated plainly: generation is a guided local search.
It has a hard budget. Exhausting the budget triggers a bounded reseed,
which is counted and reported as a metric. At standard densities
(≤ ~21%, i.e. Expert 99/480) reseeds should be rare; benchmarks must
confirm this.

---

# Architecture

## Packages

```text
board/        Grid geometry, mine layout, clues, opening area
solver/       Constraints, rule engine, enumeration, probability
proof/        Independent ProofChecker and proof_digest
              (ProofStep and Proof live in solver/)
generator/    Solver-guided construction, repairs, difficulty control
analysis/     Read-only: metrics, proof graph, explanations
game/         Pure game state: reveal, flag, chord, win/loss, save/load;
              Session, the app's game flow without widgets;
              KeyboardCursor, keyboard play's cursor;
              Bindings, MouseController and Settings (settings.json);
              custom boards (boards.json) and the board editor's logic
ui/           Tkinter front end (thin; all logic lives in game/)
analytics/    Benchmarks
tools/        Docstring audit, benchmark runner
tests/        Mirrors the package tree
```

## Dependency Direction

Each package may import only the packages listed for it; this is
enforced by `tests/test_architecture.py`.

```text
board      -> (nothing)
solver     -> board
proof      -> board, solver
analysis   -> board, solver
generator  -> board, solver, proof, analysis
game       -> board, solver, proof, generator, analysis
ui         -> board, solver, proof, generator, analysis, game
analytics  -> board, solver, proof, generator, analysis, game
```

Nothing imports `analytics`.

- `solver` never imports `generator`, `game` or `ui`.
- `analysis` is read-only. It never mutates proofs, boards or state.
- Probability lives in `solver`, because it is a consumer of
  enumeration. It never influences generation.
- Architecture tests enforce these edges by inspecting imports.

## Cell Identity

A cell is an `int` id `y * width + x`. `Grid(width, height)` owns
coordinate conversion and precomputed neighbor tuples. No other module
does `% width` arithmetic.

---

# Core Model

## Board and Views

- `Board`: grid, frozen mine set, clue array. Immutable.
- `KnowledgeState`: what is known at a point in solving:
  revealed safe cells (with their clues), proven mines, total mines.
  Immutable; updates return new instances.
- `Oracle`: wraps a `Board` and reveals a cell's clue (including zero
  cascades) when the solver proves the cell safe. Used by generator,
  verifier and auto-solver. The game uses the player's real reveals.

## Constraints

`Constraint(cells: frozenset[int], mines: int, source: Source)`, where
`source` records provenance: a revealed cell, the global count, or a
derivation.

Constraint extraction from a `KnowledgeState`:

- Each revealed cell with unknown neighbors gives
  `{unknown neighbors} = clue − (proven mines among its neighbors)`.
- The global constraint is
  `{all unknown cells} = total mines − proven mines`.
- Reduction: substitute known cells, drop empty constraints, merge
  duplicates. A contradiction (negative total, or total > size) raises
  `ContradictionError`, which during generation means a bug.

The existing `Constraint` and `ConstraintSystem` are kept and extended
with `source` and `reduce(known_safe, known_mines)`.

---

# Rule Engine

Rules are grouped into tiers. Each rule is a pure function from the
reduced constraint system to zero or more `Deduction`s:
`(rule, tier, premises, safe cells, mine cells)`. Premises are the exact
constraints used, so every deduction can be explained and checked.

| Tier | Rules | Scope |
|------|-------|-------|
| T0 | Zero, Full | One constraint |
| T1 | Pair: subset and overlap, using bound reasoning | Two constraints sharing cells |
| T2 | Local enumeration: a cell fixed in every model of a connected region | One region, size ≤ `region_cap` |
| T3 | Global count: region model-count tables combined with the off-frontier cells and the remaining mine total | Whole board |

Notes:

- Subset is the special case of the pair rule. One implementation; the
  reported rule name (`Subset` or `Overlap`) records which case fired.
- The pair rule considers each unordered pair once. This removes the
  duplicate steps produced by the old code.
- No SAT, CDCL or clause learning. T2/T3 use exact backtracking (see
  Enumeration). Revision 1's optional "L5 SAT layer" is dropped.

## Propagation to a Fixpoint

```text
loop:
    reduce constraints with all known cells
    find deductions at the lowest tier that yields any
    if none at any allowed tier: stop (solved or stuck)
    record one Proof step per deduction
    apply: mark mines; reveal safe cells through the Oracle
           (new clues and zero cascades enter the state)
```

- Lowest tier first keeps proofs as simple as possible and makes the
  tier mix a faithful difficulty signal.
- Within a tier, deterministic order: sorted by smallest premise cell.
- Output: `SolveResult(status, proof, final_state, metrics)`, where
  status is `SOLVED` or `STUCK` (with the stuck frontier).

---

# Enumeration

Used by T2, T3, probability and hints.

- **Regions.** Split frontier constraints (global excluded) into
  connected components by shared cells. The existing `RegionDecomposer`
  is kept.
- **Per-region backtracking.** Order cells by constraint degree.
  Propagate bounds at each node; prune when any constraint becomes
  impossible.
- **Count tables.** For each region, map each mine total k to:
  number of models, and per-cell mine counts across those models.
  Exact Python ints.
- **Global combination.** Convolve the region tables. Weight each
  combination by C(U, M − k), where U is the number of off-frontier
  unknown cells, M the remaining mines and k the frontier mine total.
  This is exact, and is what Revision 1's engine got wrong.
- **Cache.** Key a region's table by its canonical constraint set only.
  The global count is applied after lookup, so one table serves every
  mine total. LRU with a fixed limit.
- **Cap.** Regions above `region_cap` cells (default 40; tuned by
  benchmark) are not enumerated. T2 skips them; probability reports
  them as `APPROXIMATE` or `UNAVAILABLE` rather than hanging.

---

# Probability Engine

Read-only. Built from enumeration tables.

- Exact mine probability for every unknown cell, including one shared
  value for all off-frontier cells. Stored as `Fraction`, exposed as
  `float`.
- Forced safe / forced mine sets: cells at probability 0 or 1.
- Shannon entropy per cell, using `entropy()` (which lives in
  `solver.probability`; `analysis` re-exports it).
- Total model count (big int) and per-region statistics.
- An inconsistent state raises `ContradictionError`. Revision 1 instead
  returned zeros silently.
- If any region exceeds `region_cap`, the result is `UNAVAILABLE` (no
  probabilities) rather than approximate: the global count couples
  every region, so one oversized region makes every value inexact.

---

# Proofs and Independent Checking

- `ProofStep(rule, premises, safe, mines, revealed)`; the tier follows
  from the rule.
- `Proof(first_click, steps)`. The generation inputs travel alongside
  it in `GeneratedBoard.request`.
- Both types live in `solver` (the solver produces them). The `proof`
  package holds only the independent `ProofChecker` and
  `proof_digest`, a canonical hash used by save files.

`ProofChecker` is the trust anchor. It is deliberately simple and
shares no code with the rule engine or enumeration beyond `Board`,
`Grid` and the constraint model. Given a board and a proof, it:

1. Replays from the first click: reveal, cascade, then step by step.
2. For each step, confirms every premise is a real, correctly reduced
   constraint of the current state.
3. Confirms each conclusion holds in every assignment of the premises'
   cells. Brute force for small premise sets, plain backtracking
   otherwise. T3 steps are checked with the global-count formula
   computed directly.
4. Confirms that at the end every safe cell is revealed and every mine
   proven.

No board reaches a player unless its proof passes. A failure is a bug
and fails the test suite; it is never a normal generation outcome.

---

# Generator

## Inputs

`GenerationRequest(width, height, mines, first_click, opening_policy,
difficulty, seed)`

Opening policies:

- `SAFE_CELL`: the clicked cell is safe.
- `OPENING` (default): the clicked cell is a zero, so its 3×3
  neighborhood is mine-free and cascades.

Mine counts that cannot fit outside the protected area are rejected up
front.

## Algorithm

1. Seeded `random.Random(seed)`; no module-level randomness anywhere.
2. Place mines uniformly outside the protected area.
3. Solve with the tiers the difficulty allows.
4. If solving gets stuck, repair:
   - Pick a stuck region. Candidate moves swap a mine between a stuck
     frontier cell and an off-frontier unknown cell. This keeps the
     mine count exact and never touches the protected area.
   - Prefer swaps that make some stuck constraint trivially decidable
     (total 0 or total = size).
   - Re-solve. Keep the move if the number of resolved cells increases;
     otherwise revert and try the next candidate.
   - Each request has a repair budget (default 10 × mines). If it is
     exhausted, reseed deterministically from the request seed and
     record a reseed. Raise `GenerationFailed` after a small reseed
     limit.
5. Once solved, enforce the difficulty floor (below).
6. Run `ProofChecker`, then publish
   `GeneratedBoard(board, proof, metrics)`.

Re-solving from scratch after each repair is the baseline. Reusing the
unaffected proof prefix is a later optimization (R9) and must produce
identical output.

## Difficulty Control

- **Ceiling:** the tiers allowed to the solver during generation. A
  board generated with tiers ≤ T is solvable with tiers ≤ T, by
  construction.
- **Floor:** a solved proof must use its top tier at least
  `min_top_steps` times (and Overlap `min_overlap` times, and a `focus`
  rule `min_focus_steps` times, for drills). A board that
  is too easy gets hardening swaps, then a reseed if the budget runs
  out. The hardening swaps are random mine/safe swaps: swaps targeted
  at lower-tier deductions were benchmarked and broke solvability more
  often.
- **Per-rule counts:** the Numba scorer counts steps per rule
  (`FastScore.steps_by_rule`, in `Rule` order) and derives the per-tier
  counts from them, so any rule can carry a floor. Parity tests compare
  the per-rule counts with the Python `Solver`. A focus rule above the
  tier ceiling is refused when the `Difficulty` is built.

| Level | Allowed tiers | Floor | Maxima | Typical size / mines |
|-------|---------------|-------|--------|----------------------|
| Beginner | T0 | — | — | 9×9 / 10 |
| Intermediate | T0–T1 | ≥ 3 T1 steps | ≤ 7 T1 steps, ≤ 1 overlap | 16×16 / 40 |
| Advanced | T0–T1 | ≥ 10 T1 steps, ≥ 3 overlap | — | 16×16 / 40 |
| Expert | T0–T2 | ≥ 1 T2 step | — | 30×16 / 99 |
| Master | T0–T3 | ≥ 1 T3 step | — | 30×16 / 99 |

Floors were calibrated from benchmark data. Expert started at ≥ 2 T2
steps, which repaired boards rarely reach (most have 0–2), so it is 1.
Custom sizes and densities are allowed for any level.

Levels are separated first by the tier they require, and the
difficulty score reflects that (see Metrics). Intermediate and Advanced
share tier T1, so Intermediate also has maxima well below Advanced's
floor. The search enforces them like the floor: steps above a maximum
count toward the deficit. Without them, 4 of 100 Intermediate boards met
Advanced's floor and the two levels overlapped on score. Saves record
the maxima only when set, so saves made before the ceiling still load
and regenerate their original boards.

---

# Metrics

Every metric has one definition, computed in `analysis`:

- `steps_by_tier`, `steps_by_rule`, `max_tier`
- `deduction_count`: cells resolved by deduction, excluding cascades
- `proof_depth`: longest dependency chain in the proof graph (the single
  definition; Revision 1 had two conflicting ones)
- `mean_available_deductions`: average number of deductions available
  at each solver round (replaces the unused "branching factor")
- `repairs`, `reseeds`, `generation_ms`
- `enumeration_nodes`, `max_region_size`, `cache_hits` / `cache_misses`

Difficulty score (calibrated in R8 on 200 seeds per level): the hardest
tier a proof needs sets a 100-point band, and a within-tier raw score
orders boards inside it without ever crossing into the next band:

- `raw = T1 + 5·T2 + 10·T3 + Overlap + 0.25·proof_depth`
- `score = 100·max_tier + 100·raw / (raw + 50)`

A plain weighted sum could not separate Expert from Master: both have
about one top-tier step on the same board size, and their sums
overlapped almost entirely.

---

# Game Features

All game rules live in `game/` as pure, fully tested code. `ui/` only
draws and forwards input. The app's game flow is `game.Session`: new
games, the first click's background generation, saving, loading
(counted as assisted), the status line and its timer, and the
best-time notice. It also runs the assists: which uses mark a game
assisted (a hint or auto step while the game is in progress, the
probability overlay, the proof list or graph), the overlay's cached
analysis, and when the proof and the replay analysis may be shown.
Assists are ignored while it is busy. `ui.App` passes input to it,
polls it while it is busy, and resets the view when its game changes.
Keyboard play's decisions live in `game/cursor.py`: where the cursor
first appears (under the pointer, or the board's middle), clamping at
the edges and hiding it on mouse use. Which key does what is
`game/bindings.py`: the Shift bit of the key event decides A versus
Shift+A, so Caps Lock does not start auto-play.

- **Classic play.** Reveal, flag, chord, restart, win/loss detection,
  mine counter, timer (time supplied by the caller), board presets.
- **Hint.** Run the solver on the player's current view (revealed cells
  only; player flags are ignored because they may be wrong). Return the
  lowest-tier available deduction. If the player has wrongly flagged a
  cell the deduction relies on, say so.
- **Hint ladder.** Pressing Hint again on the same position gives more:
  the region to look at (columns and rows, the clues outlined), then the
  rule and its clues, then the full explanation. Each level marks the
  game with its own assist (`HINT_REGION`, `HINT_RULE`, `HINT_CELL`).
  Any move (flags included), an undo or a new game starts the ladder
  again. Its decisions are in `game/practice.py` and `Session.hint`;
  the wrong-flag warning appears only at the last level.
- **Safety check.** A practice toggle ("Confirm risky clicks", off by
  default, not persisted). When on, `Session.needs_confirmation(cell)`
  is true if a reveal or chord would open a cell that the opened cells
  do not prove safe (the solver's safe conclusions on
  `game.knowledge()`); the UI then asks, and the move is played or
  dropped. Mouse and keyboard share `App.open_cell`. `SAFETY_CHECK` is
  marked only when the question is asked; nothing is checked before the
  first click.
- **Safe mark.** A third state of a hidden cell next to the flag: "I
  think this is safe" (not an assist). `Game` keeps `marks`; a mark and a
  flag exclude each other, opening a cell clears its mark, and marks
  change neither chords nor the mine counter. `MoveKind.MARK` and
  `UNMARK` are recorded like flags (they open nothing); placing a flag on
  a marked cell records an unmark first, and the reverse records an
  unflag first, so every fold over flags stays correct. Marks are not a
  save field: `Game.restore` folds them from the moves
  (`moves.marked_cells`). Input is the bindable action `mark_cell` (key
  M) and the mouse option `cycle_mark`: the flag button then asks for
  `MouseAction.CYCLE` and `Game.cycle` steps hidden, flag, mark, hidden.
  Replay judges a mark like a flag, mirrored: provably safe is forced,
  unproven is an assumption, on a mine is wrong (`wrong_marks`, and the
  `marks` counts in `ReplaySummary`). Game summaries, progress curves and
  skill analysis ignore marks.
- **Notes.** A fourth state of a hidden cell with no meaning of its own
  (the player's reminder), drawn as a blue-ish inset border beside the
  mark's red-ish one. `Game.cycle_mark` steps hidden, mark, note,
  hidden; the middle button (on its press, outside chords) and the
  `mark_cell` key use it. A cell carries at most one of a flag, a mark
  and a note; `MoveKind.NOTE` and `UNNOTE` are recorded like marks,
  restored by `moves.noted_cells`, are in `MARK_KINDS` (so summaries
  and curves ignore them), and replay shows but does not judge them.
- **Effective numbers.** View > Effective numbers (saved in
  `settings.json`, not an assist): each opened number is drawn as its
  clue minus its adjacent flags, in a warning color when negative. The
  computation is the pure `game.overlays.effective_numbers`.
- **Wrong-flag warning.** Assist > Warn on wrong flags (not saved).
  `Session.flag_warnings` returns, from the solver's safe conclusions on
  `game.knowledge()`, the flags on proven-safe cells and the numbers with
  more adjacent flags than their clue; the view outlines them in red.
  `AssistKind.FLAG_CHECK` marks the game assisted whenever the check
  runs while the game is in progress, as the probability overlay does.
  It shares the cached safe set with the safety check.
- **Explain move.** Show the premises as highlighted cells with their
  constraints, the rule, and the conclusion in plain language.
- **Probability overlay.** Mine % per unknown cell from the probability
  engine. Shows "approximate" when a region exceeds the cap.
- **Proof viewer.** Step list with board highlighting. A graph view uses
  the existing `ProofGraph` and is optional polish.
- **Auto-solver.** Step, or play automatically, using the same solver.
  Replays the published proof.
- **Save / load.** JSON holding size, mines, layout, revealed, flags,
  elapsed time, difficulty, seed and a proof hash. Loading checks the
  proof hash against the regenerated proof. Saves also hold the move
  history (an optional `moves` key, so older saves still load). The
  request has two kinds: a generated board's holds its seed and
  difficulty; a board from the editor holds its `layout` and `name` in
  place of them (no `difficulty`, no `seed`), and loading solves it
  again and requires it to be no-guess. A request with a `layout` key is
  a layout request, so existing saves and the golden save are unchanged.
- **Undo a losing move (practice).** After a loss, go back to just
  before the fatal move: the cells it opened close again, flags stay and
  the time on the loss screen does not count. The loss stays recorded as
  it was, the game counts as assisted, and nothing more is recorded for
  it, so undo cannot erase a loss. A lost game loaded from a save without
  a move history cannot be undone.
- **Game history.** Every counted game (won, lost, abandoned) becomes a
  versioned `GameRecord` in `game/history.py`: id, wall-clock start and
  end, mode (`level`, `drill`, `rung` or `custom`, plus a name), level,
  outcome, seconds, the assists used, the board (size, mines, first
  click), the timed moves, a derived `summary` and an `analysis` slot
  that later features fill (per-rule replay results). A record is full
  (board and moves) or pruned (summary only); everything derived works
  from a pruned record. The history is the single source of truth:
  statistics, best times, streaks, goals and later charts are folds of
  it, and only `level` records enter the statistics, so drills, ladder
  and custom games can be stored without touching them. Storage is a
  `history/` directory next to `stats.json` (so `MS5_STATS` moves it
  too): an append-only `current.jsonl`, rolled into `NNNN.jsonl.xz`
  (lzma, standard library) every 500 records. At each roll, only the
  newest 2,000 records and the record holding each mode's best time keep
  their board and moves; the rest are rewritten, atomically, as
  summaries. The reader returns all records oldest first, skips a
  truncated last line and a record that a cut-short roll left in two
  files. `stats.json` is a cache with a version and a stamp of the
  history; it is rebuilt when missing or stale. Reset statistics clears
  the history.
- **Per-game metrics** are computed when the game is recorded and kept in
  `summary`: efficiency (clicks per opened cell, wasted clicks), pace
  (seconds to the first move after the opening click, longest pause,
  mean time between moves) and accuracy (flag precision against the
  mines, undos, lost). `min_clicks` is the fewest clicks that open every
  safe cell without flags (`analysis/min_clicks.py`: each opening, a
  connected region of zero cells with its border, costs one click, plus
  one for each safe number that no opening touches), and `efficiency`
  is that minimum over the clicks made in a won game (above 1 when
  chords saved clicks). Records written before these two fields existed
  read them as unknown; `Summary.from_json` accepts that and still
  rejects any other missing or extra field. The win notice, the
  Statistics window (mean over unassisted wins) and the end of the
  replay show them.
- **Goals** (`game/goals.py`): a win streak, a best time under N seconds
  or N wins, each at one level. Targets are in `goals.json` next to the
  history; progress is read from the statistics (so it counts only
  unassisted preset games) and shown in the Statistics window, where
  goals are added and removed. **Export history** (Game menu) writes one
  CSV row per record, pruned ones included.
- **Replay analysis.** After a game ends, step through it move by move.
  Each move is judged on what the player could see: provably safe
  (forced), or a guess with its mine probability. For a guess with a
  provably safe alternative, an arrow points at the move to play and the
  deduction is explained. Flags are judged too: a flag the solver could
  not prove is an assumption, one on a safe cell is a bad assumption,
  and a chord that relied on a wrong flag is called out. The analysis runs in a background thread. It
  is refused while a game is in progress, because it would act as a
  hint. Two toggles in the replay window draw more. *Thinking time*
  shades each opened cell by the pause before the move that opened it
  (`game/thinking.py`: the gap since the previous move on the game
  clock, five levels on a square-root scale of the longest pause, with
  a legend). *Proof's run* shows a second, smaller board that plays the
  published proof's order (`game/proof_run.py`), kept level with the
  number of safe cells you have open, and lists the regions you opened
  much earlier or later than the proof (neighboring cells whose share of
  opened cells at their stage differs by 25 points or more; the cells of
  one move or proof step count as opened together).
- **Skill analysis and the sitting summary** (`game/skills.py`). Every
  recorded game with its moves is judged on a background thread by the
  replay analysis, and a `SkillReport` is stored in the record's
  `analysis`, so it survives pruning. Per proof rule it counts moves
  *found* (forced moves, credited to the rule that proves them), chances
  *missed* (guesses made while a safe cell was provable, charged to the
  rule that proves the replay's suggestion) and the thinking time before
  found moves (the gap since the previous move). The rule a cell needs is
  that of the first solver step that decides it, raised to the highest
  tier in the chain of earlier steps it relies on: the middle of a 1-2-1
  is decided by Zero, but needs Subset. Guesses with no provable
  alternative and moves too large to judge are counted apart; the
  opening and auto steps are not judged. The worker only reads the
  history: `SkillTracker.poll`, run on the app's tick, writes results
  with `HistoryStore.set_analysis` (which rewrites the file holding the
  record and leaves the stamp alone), so it never races an append. A
  game whose analysis was cut short by quitting is picked up on the next
  start (the newest 50 unanalyzed records). Totals and the weakest rule
  (highest miss rate; Phase 3b's "Recommended" uses it) count unassisted
  games only. **Game > Sitting summary…** describes the games recorded
  since the app started: counts and best time per mode, the per-rule
  results and the weakest rule. It is also shown once when you quit,
  after at least one game was recorded; closing it finishes quitting.
- **Personal bests and the ghost** (`game/bests.py`). The best of a mode
  is its fastest unassisted win (earliest on a tie), derived from the
  history and keyed by `Mode.key`, so drills and ladder rungs get bests
  too. For a full record, the splits are the game-clock times at which
  the opened safe cells (undos applied) first reached 25%, 50% and 75%,
  and the progress curve is the share open over time. `BestBook` reads
  the history once, when first needed, and `StatsRecorder` keeps it
  current through its `listeners` hook as games are recorded. A level
  win's notice shows the splits against the previous best's ("New best
  time! 41.2 s (25% 6.1 s -0.8, ...)"), or the gap to the best when it
  is not one; assisted games set and compare nothing. The notice is
  clipped to the status bar's two lines, so on a narrow board the last
  splits may not show; the Statistics window lists them. **View > Ghost
  of best run** (off by default) draws a strip under the status bar
  with your share of safe cells and the best run's share at the same
  game-clock time, and how many seconds ahead or behind you are. It
  reads only the clock and the number of open cells, so it shows
  nothing about the board and is not an assist. It is hidden on boards
  that are not recorded and when the mode has no best. Its decisions are in
  `game/`; `ui/ghost_strip.py` only draws, and `tools/ui_smoke.py`
  checks it.
- **Charts** (`game/charts.py`, `ui/charts_window.py`). **Game > Charts…**
  plots the history for one mode (a level, or a drill or rung, grouped
  by `Mode.key`) over all games, the last 100 or the last 20: win rate
  (rolling over 20 games), times of won games with the best so far,
  streaks (wins up, games without a win down), the miss rate per rule
  (rolling over 20 analyzed games; the five most-missed rules, from
  each record's stored report) and split times (25/50/75%, as in
  `game.bests`). Which games count follows the statistics: unassisted
  games of the mode, any outcome, with an abandoned game counting as
  played and ending a streak. The x axis is the game's number among
  them, so a range keeps the full run's numbers. Pruned records work
  in every chart but the splits, which need the moves. `game/charts.py`
  is pure (series, ranges and tick values as dataclasses) and fully
  tested; the window only draws them on a Tk canvas, one chart at a time
  with a radio button each, and redraws on resize. An empty history or a
  chart with nothing to show gets a message.
- **Training: drills, the ladder and Recommended** (`game/training.py`,
  the **Training** menu). A *drill* is a 9×9 board that needs one focus
  rule (`Difficulty.focus`): Zero and Full 12 times, Subset 6 times with
  no Overlap, Overlap 4 times, Region and Global once (larger counts for
  those two often find no board this small). Each was measured to
  generate in well under a second from any first click. The *ladder* has
  nine rungs: the five presets with steps between them (9×9 with one
  pair deduction, 12×12 with two, 20×16 needing Region, and 30×16
  needing three Region steps before Master). An unassisted win moves you
  up a rung; two losses in a row move you down one, where an abandoned
  game counts as a loss and an assisted loss still counts; an assisted
  win changes nothing. The position is folded from the rung records of
  the history (`Ladder`, read once like `BestBook` and kept current by
  a `StatsRecorder` listener), so it needs no state of its own.
  *Recommended* is the drill for `weakest_rule` over the newest 100
  unassisted games with a skill report. Drill and rung games are
  recorded with `StatsRecorder.start(..., mode=Mode(DRILL|RUNG, name))`:
  they have their own bests, ghost and skill reports and never touch the
  statistics. New Game (F2) repeats what was played (the same drill, or
  the current rung); choosing a level or loading a save leaves training.
  The window title names the drill or rung, and the panel says each
  ladder move. A game left for another is recorded as abandoned before
  the next is chosen (`StatsRecorder.abandon`), so the next rung
  reflects it.
- **Puzzles: find the move and the flash quiz** (`game/positions.py`,
  `game/practice_log.py`, `game/puzzles.py`, `ui/puzzle_window.py`, the
  **Training** menu). A *position* is a board and its open cells (no
  flags: the solver ignores them), taken from a recorded game before one
  of its moves or from a generated board after some proof steps;
  `deductions` lists what the open cells alone prove. *Find the move*
  replays the newest full records whose skill report counts a miss and
  deals each guess that had a provably safe alternative; any provably
  safe pick solves it, and a puzzle solved once is not dealt again. The
  *flash quiz* takes a fresh board of a level and a point of its proof,
  preferring points just before a step at the level's top tier and at
  most 8 required cells; the player picks every cell the level's
  reasoning proves safe within 30 s (cells only a higher rule proves
  count as found if picked, and are never missed). `PuzzleRunner` deals
  on a thread, times and grades. Every attempt goes to the *practice
  log*, a `practice` directory beside the history with the same
  active-file-and-xz-segments layout (rolled every 1,000 attempts, never
  pruned). Puzzles never touch the statistics, bests or the ladder.
- **Review** (`game/review.py`, **Training > Review due puzzles…**). A
  Leitner schedule folded from the practice log, with no state of its
  own. An item is a FIND or QUIZ key with at least one attempt that was
  not correct. Folding its attempts oldest first, a wrong attempt puts it
  in box 1 and a correct one moves it up (boxes 1 to 5, waiting 1, 2, 4,
  8 and 16 days from the last attempt's `ended`); a correct attempt in
  box 5 retires it until it is missed again. Keys only ever answered
  correctly are never reviewed. A review rebuilds the puzzle from its
  latest attempt's position, keeping kind and key, so answers fold back
  into the same item; a quiz attempt now logs its `tier` (the level's
  top tier, which decides the required cells), and one logged before that
  is rebuilt at the full tier. The quiz keeps its 30 s limit. Review
  attempts log `"review": true`. An item dealt in a sitting is not dealt
  again in it, even if skipped. The window is the puzzle window with a
  runner of kind `None`; when nothing is due it says when the next item
  falls due. The menu cannot relabel an entry, so the label stays fixed
  and does not show a due count.
- **Probability training** (`game/estimation.py`,
  `ui/probability_window.py`, **Training > Probability training…**). A
  fresh board of a level (chosen in the window) at a random point of its
  proof, and one hidden cell the open numbers cannot decide. The player
  sets an estimate of its mine chance in whole percent with a slider;
  the answer is the exact probability over every layout that fits the
  open numbers and the mine count. The probabilities are computed after
  the Python `Solver` has decided what it can (no oracle), which keeps
  every enumerated region small even on Expert and Master; the
  undecided cells' chances are the same either way. The cell is taken
  from beside the open numbers three times in four when one is there.
  The score is the error in percentage points; within 10 points counts
  as correct in the log (`found` 1, else `wrong` 1). Once graded, every
  hidden cell shows its exact chance, as the overlay does. Attempts are
  `PuzzleKind.PROBABILITY` with `estimate`, `truth`, `exact` and `error`
  in their data, and are not reviewed. The window's Calibration button
  charts every logged estimate: bands of 10 points, each drawn at its
  mean estimate against its mean true chance, beside the diagonal, with
  the count, mean error and share within 10 points. The chart is a
  `game.Chart` (`ChartKind.CALIBRATION`, outside `HISTORY_CHARTS`) drawn
  by `ui/chart_canvas.py`, which the history's charts window also uses.
- **Pattern library and lessons** (`game/patterns.py`,
  `game/lessons.py`, `ui/lesson_window.py`, **Training > Lessons…**).
  A pattern is a small position written as rows of symbols (digits are
  open cells; `*` and `.` are hidden mines and safe cells it leaves
  undecided; `m` and `s` are the hidden mines and safe cells it proves),
  with walls at the board's edges. Parsing checks every digit against
  the mines and that no open 0 touches a hidden cell. The tests check
  each pattern against the solver: its rule proves the conclusion, the
  tier below does not, and `proving_rule` names the pattern's rule. The
  solver may decide more than the conclusion, since a wall can settle
  cells beside the pattern. There are 14 patterns, at least one per
  rule. A lesson per rule has a short text, its patterns (the answer is
  outlined only after Show answer), then puzzles, then the rule's drill.
  Lesson puzzles (`PuzzleKind.LESSON`, untimed, graded like the quiz)
  come from fresh drill boards of the rule, just before one of its
  proof steps; the required cells are those the solver proves up to the
  lesson's tier, and a position is used only when `proving_rule` over
  them is the lesson's own rule. A safe cell found at T0 always comes
  from Zero, so the Full lesson asks for the mines (`Puzzle.mines`).
  Keys are `lesson:<rule>:<position key>`. Progress is folded from the
  practice log: different lesson puzzles solved, passed at 5. Lesson
  attempts are not reviewed. The window opens at the first lesson not
  passed and reads the progress again when it gets the focus.
- **Skill ratings** (`game/rating.py`, `ui/rating_window.py`, the
  Statistics window). A rating per rule, folded from the history with no
  state of its own, like a chess rating with each game a match against
  the rule. Unassisted games of every mode with a skill report count, in
  the history's order; a game counts for a rule when its report gives
  the rule a chance (a deduction found or missed), and those chances are
  what the board needed of it. The score is the share found; the
  expected score is `1 / (1 + 10 ** ((1500 - rating) / 400))`, so 1500
  expects half, 1882 nine in ten and 2104 97%; the rating moves by
  `80 * chances / (chances + 10) * (score - expected)`, so a board that
  needed the rule many times counts almost fully and one chance counts
  little. Every rule starts at 1500; a rule with no chance has no
  rating, and one with fewer than 5 games is marked new. Statistics
  lists each rule's rating, its change over its last 10 games, its games
  and the share found, and its Rating chart… button opens the chart
  (`ChartKind.RATINGS`, outside `HISTORY_CHARTS` since it spans every
  mode): one line per rated rule over the counted games, with the
  history's ranges, drawn by `ui/chart_canvas.py`.
- **The weekly plan** (`game/weekly.py`, `ui/week_window.py`,
  **Training > This week…**). A week starts on Monday at midnight, local
  time, and the plan is built from what was known then, so it stays the
  same all week. The focus is two rules: those rated below 2100 (about
  97% found), lowest first, then rules not met yet, easiest first, then
  the rest (`Ratings.weakest`). Per focus rule: win 2 of its drills, and
  pass its lesson, or, if it was passed before the week, solve 3 more of
  its lesson puzzles. Then review the puzzles due when the week started
  (up to 10; no task when none were), and a level goal: the hardest
  level won unassisted before the week (Beginner before any win), 3 wins
  there, or 1 win at the next level once at least 10 of its last 20
  games were played and half of them won. Progress is folded from this
  week's unassisted wins, correct lesson attempts (a lesson counts all
  its puzzles, since passing it is not a weekly matter) and review
  attempts. Each task has a button that starts it: the drill, the
  lesson, its puzzles, the review or a game at the level. The window
  reads the plan again when it gets the focus, updating its rows in
  place so a click that focuses it is not lost.
- **Pause and autosave** (`game/autosave.py`, `game.Session`). Pause is
  F3 (or the Pause key), the status bar's Pause button and Game > Pause.
  It covers the board and stops the game clock; a click on the cover
  resumes. Preferences > Pause pauses when the app loses the focus to
  another app or is minimized; the app's own dialogs do not pause. The
  autosave, `autosave.json` beside the statistics, wraps the normal save
  with the record's identity and the assists used. It is written
  atomically after each move, on pause and on quit, and removed once the
  game is recorded; practice after an undone loss is not autosaved. On
  start the app offers to resume: a resumed game is the same game (not
  loaded, recorded once when it ends), and declining, or a board that no
  longer verifies, records it as abandoned. It works for levels, drills,
  rungs and custom games (a mode of `null` is a loaded board that is
  not recorded, such as a drill's save).
- **Settings** (`game/bindings.py`, `game/mouse.py`,
  `game/settings.py`, `ui/preferences_window.py`). **Game >
  Preferences…** (and the app menu's Preferences on macOS) rebinds every
  keyboard action: new game, undo, save, open, hint, probability
  overlay, auto step, auto play, the four cursor moves, open or chord at
  the cursor, flag at the cursor, and the three zoom actions. A key is a
  canonical spec such as `Mod+s` or `Shift+a` (`Mod` is Cmd on macOS,
  Ctrl elsewhere); Shift+A and A are different keys. `Bindings.rebound`
  refuses a key another action uses and the reserved keys (Escape,
  Mod+q, Alt+F4, Alt+Tab), and rebinding replaces all of an action's
  keys (open has Space and Enter by default). The app binds one `<Key>`
  event and looks the action up, and the menus show the current keys.
  Mouse options: open on release, two-button chord (both buttons then
  act on release, so a chord cancels the two clicks) and swapped
  buttons; `MouseController` decides, and the app only reports presses
  and releases. Zoom (a factor, snapped to the nearest level) and the
  ghost toggle persist, and `pause_on_focus_loss` is kept for the pause
  feature. All of it is `settings.json`, versioned, beside the history
  and `stats.json` (so `MS5_STATS` moves it). A missing, unreadable or
  other-version file gives the defaults, with no migration code; bad
  bindings reset together and any other bad value on its own. Saves are
  atomic (temporary file, then replace).
- **Why not? and counterexamples** (`solver/witness.py`,
  `game/whynot.py`, `ui/whynot_window.py`). Assist > Why not?… (W), then a
  click on a hidden cell, answers why it can or cannot be decided from
  the open cells. If the Python `Solver` decides it, the deduction is
  highlighted as a hint. Otherwise `find_layout` looks for a whole layout
  with a mine on the cell and one without: frontier regions are searched
  independently (any model first; if the mine total does not fit, one
  model per count, combined like a knapsack), interior mines go to a fixed
  shuffled order, and a node budget (200,000) bounds the search. Both
  found: undecided, and the window draws the two layouts. One found: the
  clues decide it beyond the solver's rules. Budget spent: unknown. It is
  checked against brute force with Hypothesis and agreed with the exact
  probabilities on Expert and Master positions (720 searches, worst
  0.2 s). Asking during play marks the game assisted (`WHY_NOT`); after
  the game, in replay and in a graded puzzle it is free.
- **Board editor and custom games** (`game/custom.py`, `game/editor.py`,
  `ui/editor_window.py`, **Game > Board editor…**). A custom board is a
  name, a size (2 to 50 cells a side), the mines and a first click that
  is not a mine. Left click places or removes a mine; right click (or
  Ctrl-click) chooses the first click. Every change is checked on a
  background thread, and a verdict for a layout that changed since is
  dropped: the Python `Solver` runs at every tier from the first click
  with the board as oracle. When it decides every cell the board is
  no-guess; its proof passes the `ProofChecker` (under `OPENING` when
  the first click's clue is 0, `SAFE_CELL` otherwise) and becomes a
  `GeneratedBoard` with the request's difficulty at T3 and no floor. The
  editor names the highest rule the proof uses (highest tier, then the
  later rule in `Rule`), since the solver takes the lowest tier that
  decides anything. Otherwise it outlines the undecided cells beside
  the cells the solver opened and shades the safe cells it never
  reached. Every safe cell is drawn with its number and every mine
  shown. Proof… lists the solver's steps (all of them, or as far as it
  got), and choosing one outlines it in the editor. Boards are saved by
  name in `boards.json` beside the statistics (versioned; a bad file
  gives no boards); saving a different layout under a taken name asks
  first. Play saves the board and starts it: a custom game opens only
  at its first click (outlined green on the board until then; another
  click is refused with a message), New Game plays it again, and it is
  recorded under the mode `custom:<name>`, outside the statistics, with
  its own bests, ghost and charts. Its skill reports count toward the
  ratings, as every mode's do. Saving a custom game writes a layout
  request; loading one records it under its mode as assisted, and the
  autosave resumes it as the same game.
- **Records and no chording** (`game/mode_records.py`, Statistics,
  **Game > No chording**). Every mode keeps records beyond time from
  its unassisted games: fewest clicks of a win (reveals and chords, as
  in the summary), best efficiency of a win, and the longest run of
  wins without placing a flag (any other unassisted game ends the run).
  `RecordBook` folds them from the history once and then follows each
  recorded game, like the bests; beating an earlier record (not setting
  the first one) is told in the panel. Statistics lists a row per mode:
  the levels, the levels without chording, then the other modes as
  first played. No chording is a check in the Game menu that starts a
  game at the current level, leaving training; while it is on, level
  games refuse chords (the panel says why) and are recorded under
  `nochord:<level>`, outside the statistics, with their own bests,
  ghost, charts and records. Drills, rungs and custom boards are played
  as usual. A loaded level game follows the option, and the autosave
  resumes a game without chording as one. The option is not saved
  between runs, like the level.

UI notes: Tkinter, cross-platform. Platform-specific touches (such as
the Windows dark title bar) are behind a platform check. Window title
and theme are configuration values.

---

# Engineering Standards

## Tooling

- Python 3.14 is the target and the version development runs on
  (`target-version = "py314"`). Numba is allowed for hot paths; all code
  stays Python.
- `ruff check` and `ruff format`. Ruff's formatter replaces Black, so
  there is one formatter.
- `mypy --strict`.
- `pytest` with `pytest-cov` and `hypothesis`.
- Coverage: 100% statement and 100% branch, enforced with
  `fail_under = 100`. `ui/` is excluded from coverage: it must stay a
  thin layer, and everything testable lives in `game/`.

## CI Sequence

```text
python tools/audit_docstrings.py
ruff format --check .
ruff check .
mypy .
pytest
```

`python tools/ci.py` runs the sequence locally, and
`.github/workflows/ci.yml` runs it on Ubuntu and Windows. Any failure
fails CI.

## Documentation

Google-style docstrings, enforced by `tools/audit_docstrings.py`, which
is authoritative.

- Required on: public classes, exceptions, functions, methods,
  properties, `@staticmethod` and `@classmethod`.
- Not required on: tests, fixtures, constants, `__init__.py` exports,
  private helpers (leading `_`), private classes and everything inside
  them, and nested functions.
- Rules:
  - A summary line is always required.
  - `Args:` when there are parameters; never on properties.
  - `Returns:` when a value is returned, including properties; never
    on constructors.
  - `Raises:` when exceptions are raised intentionally.
- The audit exits non-zero on any violation. Its default roots must
  match `[tool.docstring_audit].paths`.

---

# Testing Strategy

Coverage is necessary but not sufficient. Each layer is checked against
a brute-force oracle.

## Oracle Tests (Hypothesis)

- **Rule soundness.** For random small constraint systems (≤ 12 cells),
  every deduction from every rule holds in all brute-force models.
- **Rule completeness, per tier.** T0 and T1 find every deduction their
  definition implies. T2 finds every cell fixed across all models of a
  region below the cap.
- **Enumeration.** Region count tables equal brute-force counts.
- **Probability.** On small full boards (e.g. 5×5) with random reveals,
  engine probabilities equal brute-force enumeration over every layout
  consistent with the view and the global mine count.
- **Checker.** Mutated proofs are rejected: a wrong conclusion, a
  missing premise, a premise not derivable from the board, or a step
  out of order.

## Generator Properties

Over thousands of seeds per preset:

- Exact mine count.
- First click safe; under `OPENING`, the click is a zero.
- The proof passes `ProofChecker`.
- Solvable within the level's tier ceiling; meets the level's floor.
- The same request produces the same board and proof.
- Within time budget; reseed rate reported.

## Unit and Integration

- Geometry, clues, reduction, each rule, propagation and cascades.
- Game state transitions: reveal, flag, chord, win, loss, save
  round-trip.
- Architecture: forbidden import edges.
- Regression: every bug found gets a test named after it.

---

# Roadmap

Each milestone lands with its tests at 100% coverage and a clean CI
run. Status is only "Done" when its acceptance criteria are demonstrated
by tests that exist in the repository.

## Existing Code: Keep, Rework, Remove

| Disposition | Items |
|-------------|-------|
| Keep (tests rewritten) | `Constraint` (adding `source`), `RegionDecomposer`, `build_clues`, `entropy`, `ProofGraph`/`ProofGraphBuilder`/`ProofGraphAnalyzer`, `ExplanationFormatter`, `BenchmarkSuite`, `tools/audit_docstrings.py` |
| Rework | `ConstraintSystem` (adding reduction), rule templates (merged into the Pair rule; premises recorded), `ProofStep`/`Proof` (moved to `solver/`), `OpeningArea`, `EnumerationCache` (region tables), `ProbabilityEngine` (rewritten on count tables), `ExplanationBuilder` (moved to `analysis/`, built from premises), `analyze_proof` |
| Remove | `ModelEnumerator` brute force, `CountConstrainedEnumerator`, `ProofRealizer`, `GlobalMineRealizer`, both `Incremental*` realizers, `ProofExpander`, `ProofExpansionStrategy`, `ProofObjectives`, `branching_factor.py`, `DifficultyTarget` presets, `ConstraintReducer`, `Constraint.normalized`, `Variable`, `EnumerationProfiler`, `generate_zero_full_proof`, `RuleAggregation`/`RuleSequenceSummary`/`ExpansionTreeProjection` (folded into metrics), the self-contained game in `main.py` |

## R0 — Foundation Reset

- Package moves per Architecture. Removal of dead code.
- `pyproject.toml`: ruff format instead of Black, `fail_under = 100`,
  Hypothesis dependency, coverage source updated.
- CI script running the full sequence; architecture-edge tests.

**Acceptance:** CI green on the reduced codebase; import-edge test in
place.

**Status: Done**, together with R1 in one commit ("R0-R1: foundation
reset, geometry and knowledge model"). Line endings were normalized to
LF and the docstring audit's default roots now match its configuration.

## R1 — Geometry and Knowledge

- `Grid`, `Board`, `OpeningArea`, `KnowledgeState`, `Oracle` with
  zero-cascade reveal, constraint extraction and reduction,
  `ContradictionError`.

**Acceptance:** extracted constraints match hand-built fixtures; cascade
matches a naive flood fill on random boards.

**Status: Done** ("R0-R1: foundation reset, geometry and knowledge
model"). The oracle cascade matches a naive flood fill on random boards
(Hypothesis).

## R2 — Rule Engine T0–T1 and ProofChecker

- Zero/Full and Pair rules with premises; propagation loop;
  `SolveResult`; `ProofStep`/`Proof`; independent `ProofChecker`.

**Acceptance:** soundness and completeness oracle tests; the checker
rejects every mutation class; the solver solves known T1 fixtures (e.g.
the 1-2-1 and 1-2-2-1 patterns).

**Status: Done** ("R2: T0-T1 rule engine, propagation and independent
ProofChecker"). The rules are sound against brute force, and pair
completeness holds for every pair. Solver proofs verify; flipped
conclusions, wrong or missing premises, reordered or repeated steps and
mismatched reveals are rejected. A solver bug that silently accepted
contradictory deductions was found and fixed.

## R3 — Generator for Beginner to Advanced

- `GenerationRequest`, seeded placement, stuck-region repair, budgets
  and reseeds, ceiling and floor control for tiers T0–T1, publishing
  checked boards.

**Acceptance:** generator properties hold for Beginner, Intermediate
and Advanced over ≥ 1,000 seeds each; p95 generation < 500 ms for
16×16/40.

**Status: Done** ("R3: solver-guided generator for Beginner to
Advanced"). All properties held over 1,000 seeds per level. After the
Numba scorer (R9), p95 for 16×16/40 is 7 ms (Intermediate) and 8 ms
(Advanced) over 100 seeds, far inside the 500 ms target (see Benchmark
Results).

## R4 — Playable Game

- `game/` state machine (reveal, flag, chord, win/loss, timer input,
  presets) and the Tkinter UI on top of it. Replaces the `main.py`
  prototype; `main.py` becomes a 10-line entry point.

**Acceptance:** game-state tests at 100%; manual smoke test on Windows
and macOS.

**Status: Done** ("R4: playable game"). Game-state tests are at 100%.
The automated UI smoke test passes on Windows and Ubuntu in CI, and the
same script passes locally on macOS (Python 3.14, Tk 9.1).

## R5 — Enumeration, T2 and T3

- Region backtracking, count tables, global combination, region cache,
  `region_cap`; T2 and T3 rules; checker support for both. Expert and
  Master generation.

**Acceptance:** enumeration oracle tests; generator properties for
Expert and Master; p95 generation < 2 s for 30×16/99.

**Status: Done** ("R5: region enumeration,
T2/T3 rules, Expert and Master generation"). Region tables, the
combined distribution, and T2/T3 soundness and completeness match brute
force. Proof-prefix reuse was brought forward from R9 to make
generation practical; it is exact (a resumed solve equals a fresh solve,
tested). The time target was met in R9 by the Numba scorer: over 100
seeds, Expert p95 is 91 ms (max 433 ms; it was about 5 s before) and
Master p95 is 49 ms.

## R6 — Probability Engine and Overlay

- Exact probabilities from tables, off-frontier probability, entropy,
  forced sets, approximate/unavailable status; UI overlay.

**Acceptance:** full-board brute-force probability oracle passes; a
typical mid-game Expert position analyzes in < 100 ms.

**Status: Done** ("R6: exact probability engine and UI overlay").
Probabilities equal brute-force enumeration over every consistent
layout. A mid-game Expert position analyzes in about 0.2 ms. An
oversized region reports `UNAVAILABLE` (see Probability Engine).

## R7 — Hints, Explanations, Proof Viewer, Auto-Solver

- Hint from the player's view, including wrong-flag detection.
- Explanations built from premises.
- Step-list proof viewer with highlighting.
- Auto-solver step and play.
- Optional graph view.

**Acceptance:** every rule has an explanation test; following hints
alone solves every generated board.

**Status: Done** ("R7: hints, explanations, auto-solver and proof
viewer"), except the optional graph view. Every rule has an explanation
test, and following hints alone wins at every level (2 seeds per level
in CI).

## R8 — Metrics, Difficulty Calibration, Benchmarks

- Metrics as defined above.
- Benchmark runner across presets × seeds, reporting p50/p95 and reseed
  rate.
- Floor and score weights calibrated from data; table updated in this
  document.

**Acceptance:** reproducible benchmark report committed; difficulty
levels separate cleanly on score.

**Status: Done** ("R8: metrics, proof graph, difficulty score and
benchmark runner"). The 100-seed report is committed as
`docs/benchmarks.md` and reproduced by
`python tools/benchmark.py --seeds 100`. The score criterion is **met**
after two changes: the tier-band score ("R8: tier-band difficulty
score") and an Intermediate ceiling ("R8: Intermediate difficulty
ceiling"). Over 100 seeds (min / p5 / median / p95 / max):

| Level | Score |
|---|---|
| Beginner | 1.5 / 2.0 / 3.4 / 5.7 / 8.3 |
| Intermediate | 110.3 / 111.1 / 115.6 / 119.7 / 123.4 |
| Advanced | 124.8 / 125.4 / 129.1 / 134.6 / 138.1 |
| Expert | 222.2 / 230.3 / 243.8 / 253.9 / 259.7 |
| Master | 328.3 / 334.4 / 344.8 / 356.1 / 360.2 |

Every adjacent pair separates completely: each level's maximum is below
the next level's minimum (8.3 < 110.3, 123.4 < 124.8, 138.1 < 222.2,
259.7 < 328.3). Before the ceiling, Intermediate reached 137.1 because
4 of 100 of its boards met Advanced's floor. With maxima of ≤ 7 T1 steps
and ≤ 1 Overlap, Intermediate's maximum over 200 seeds is 123.4.
The ceiling changed one of the three Intermediate golden cases; every
other level's boards, proofs and statistics are unchanged.

## R9 — Persistence and Performance

- Save/load.
- Proof-prefix reuse during repair.
- Bitmask constraint representation in hot paths, if profiling shows
  it is needed.
- Optional parallel region enumeration, only if benchmarks justify it.

**Acceptance:** save round-trip tests; optimizations produce identical
boards and proofs for fixed seeds (golden tests) and meet R8 targets
with margin.

**Status: Done.** Save/load is done ("R9 (part 1): save and
load"): JSON with the request, layout and proof hash, and loading
regenerates, verifies and validates. Proof-prefix reuse landed in R5.
Numba acceleration is done ("R9 (part 2): Numba fast scorer for the
generator's local search"): a jitted scorer reproduces the Python
solver's decided cells and per-tier step counts exactly (parity tests,
plus a kernel-coverage run with JIT disabled), and boards, proofs and
statistics are identical to before. Expert p95 fell from about 3.6 s to
about 0.1 s. Parallel generation followed: seeded attempts run in a
persistent worker pool and the lowest-numbered success wins, so results
are identical to sequential generation (tested). The app uses up to 4
workers, which cut Expert p95 from 95 ms to 64 ms over 100 seeds. Golden
tests are in place: 15 fixed-seed golden cases plus a golden save file,
checked sequentially and with a worker pool.

---

# Implementation Deviations

Decisions made during implementation that depart from the plan above
(the plan text has been updated where noted):

- **R0 and R1 merged.** Keeping R0 alone green would have meant writing
  tests for board and constraint code that R1 replaced immediately.
- **Proof-prefix reuse moved from R9 to R5.** Without it, Expert
  generation re-solved whole boards after every swap. It is exact: a
  round whose starting state has not opened any cell a swap affects
  sees identical constraints, and a test checks resumed solves against
  fresh ones.
- **Proof types live in `solver`.** `ProofStep` and `Proof` are produced
  by the solver; `proof/` holds the independent checker and
  `proof_digest`. The checker still shares no rule or enumeration code.
- **`analysis` may import `board` and `solver`** (for `Grid` and proof
  types). The enforced edges are listed under Dependency Direction.
- **Probability is `UNAVAILABLE`, not approximate,** when a region
  exceeds the cap.
- **`entropy` lives in `solver.probability`;** `analysis` re-exports it.
- **Expert floor is 1 T2 step,** not 2 (see Difficulty Control).
- **Hardening uses random swaps;** targeted swaps benchmarked worse.
- **Pocket repairs:** when the unknown cells are pockets with no opened
  neighbor (often enclosed by mines), they become the repair targets.
  Without this, such layouts were abandoned after a few attempts.
- **The score is banded by required tier,** and **Intermediate has
  maxima** (≤ 7 T1 steps, ≤ 1 Overlap). A plain weighted sum could not
  separate Expert from Master, and Intermediate boards sometimes met
  Advanced's floor.
- **Python 3.14 is the target and the development interpreter;** Numba
  is used for the generator's scoring kernel (`solver/fast.py`), and the
  Python solver remains the source of truth for proofs.
- **The R4 smoke test is automated** (`tools/ui_smoke.py`) and runs in CI
  on Windows and Ubuntu instead of being run by hand.
- **The docstring audit skips private classes and nested functions,**
  in line with the existing exemption for private helpers.
- **Move history is recorded by `Game` and saved as `moves`.** Each
  move stores the cells it asked to open and the cells it actually
  opened, so a replay does not depend on flags. Placing and removing a
  flag are moves too (kinds `flag` and `unflag`), so replay can judge
  them; the flags a chord relied on follow from its skipped neighbors.
  An undo is appended as a move of kind `undo`, keeping the losing move,
  so replay shows both. A save without `moves`
  loads but cannot be replayed, and a game continued from one never
  writes a partial history. The golden save gained a `moves` key; the
  golden boards and proofs are unchanged.
- **Moves are timed; there is no compatibility with older data.** Each
  move carries `at`, seconds on the game clock (`Game.elapsed`), as a
  sixth item of its JSON form, so `toggle_flag` takes `now`. Old saves
  and the old `stats.json` no longer load. The golden save was
  regenerated again (boards and proofs unchanged). `stats.json` is
  version 2, a cache of the history.
- **History bookkeeping choices.** `Outcome` lives in `game/history.py`
  (re-exported by `game`). A game without a complete move log (loaded
  from a save without moves) is stored as a pruned record with an empty
  summary. A chord with nothing to open is not a move in the log, so
  `wasted_clicks` counts only clicks that opened nothing and flags that
  were removed again. `StatsRecorder.start` takes `now` to time an
  abandoned game. Goals are kept outside `StatsRecorder` because their
  progress reads `Stats`.
- **The first board does not wait for the worker pool.** The app starts
  the pool with `Generator.start(background=True)`: a daemon thread
  loads the Numba kernels in the app's process, then starts and warms
  the workers. Until that finishes (or if it fails), `generate` runs the
  attempts in the app's process. That gives the same board, because
  attempts are pure functions of the request and the attempt number.
  Loading the kernels in-process first also means that, with an empty
  Numba cache, they are compiled once and the workers load them from
  the cache. The built Windows app compiles them in 9.7 s at first
  launch; once they are cached, they load in 0.2 s and the pool starts
  in 0.8 s (release run 49926065320). Shipping a prebuilt Numba cache
  inside the app was considered and dropped. It would only shorten
  that first launch, and it would need a custom cache locator plus
  kernels compiled for a generic CPU.

---

# Benchmark Results

100 seeds per level, first click in the center, sequential generation,
Python 3.14.11 on an Apple Silicon Mac. Full tables, scores and mean
steps per tier are in [docs/benchmarks.md](docs/benchmarks.md).

| Level | p50 | p95 | Max | Mean reseeds | Score range (median) |
|---|---|---|---|---|---|
| Beginner | 1 ms | 1 ms | 149 ms* | 0.05 | 1.5–8.3 (3.4) |
| Intermediate | 4 ms | 7 ms | 10 ms | 0.19 | 110.3–123.4 (115.6) |
| Advanced | 5 ms | 8 ms | 13 ms | 0.30 | 124.8–138.1 (129.1) |
| Expert | 39 ms | 91 ms | 433 ms | 1.14 | 222.2–259.7 (243.8) |
| Master | 13 ms | 49 ms | 108 ms | 0.26 | 328.3–360.2 (344.8) |

\* The first board of a run loads the compiled kernels from Numba's
cache; later boards are unaffected. No generation failed.

With 4 workers, Expert p95 is 64 ms (from 95 ms) and Master p95 is
36 ms (from 49 ms). Expert's median also improves, from 39 ms to
31 ms; Master's stays within noise (13 ms to 15 ms).

---

# Non-Negotiable Rules

- No board reaches the player without a proof that passes the
  independent `ProofChecker`.
- The mine count is exact. The first click is safe, and under
  `OPENING` it is a zero.
- The same request and seed always yield the same board and proof.
- Generation is bounded. Budget exhaustion is reported, never an
  infinite loop.
- Probability and analysis never influence generation.
- Every solver, enumeration and probability result is tested against a
  brute-force oracle. Coverage alone is not evidence of correctness.
- A milestone is "Done" only when its acceptance tests are in the
  repository and passing.
