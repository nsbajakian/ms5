# Mutation testing

Coverage shows which lines the tests run, not whether the tests would
notice those lines being wrong. Mutation testing checks the second: it
makes one small change to the code (a *mutant*), runs the tests, and
expects a failure. A mutant that survives points at behavior no test
pins down.

## How to run

```bash
python tools/mutation.py --jobs 8 --out mutation.json
```

`tools/mutation.py` is a small AST mutator, used instead of mutmut for
control over targets and Python 3.14 support. It copies the repository
into scratch directories, so the working tree is never modified, and
applies one mutant at a time:

- comparisons swapped (`==`/`!=`, `<`/`<=`, `>`/`>=`, `in`/`not in`,
  `is`/`is not`)
- arithmetic and set operators swapped (`+`/`-`, `*`, `|`/`&`)
- `and`/`or` swapped, `not` and unary minus removed
- integer constants incremented, `True`/`False` flipped
- `max`/`min` swapped
- `raise`, `continue` and `break` replaced by `pass`

Each mutant runs its module's test subset with `-x` and fixed Hypothesis
seeds. A survivor is re-run against the whole suite before it is
reported. A run that takes far longer than the baseline counts as a
*timeout*: the mutant caused an infinite loop, which counts as killed.

It is not part of the pull request checks: a full run is over 500
mutants, about 15 minutes on 8 cores, far longer than the rest of CI
combined. Run it after changing any target module.

A weekly workflow (`.github/workflows/mutation.yml`, also run by hand)
runs it with `--baseline tools/mutation_baseline.json`, which fails when
a module has more survivors than the file allows. The allowance is each
module's equivalent mutants (below). After killing a survivor or
confirming a new equivalent one, record the counts again:

```bash
python tools/mutation.py --write-baseline tools/mutation_baseline.json
```

Targets: `solver/constraint.py`, `solver/rules.py`,
`solver/enumeration.py`, `solver/probability.py`, `proof/checker.py`,
`game/replay.py`, `game/stats.py`, `game/save.py`,
`generator/difficulty.py`.
`solver/fast.py` is not mutated: it is compiled by Numba, and its
behavior is already pinned by the parity tests against the Python
solver.

## Results: solver and checker

Before the new tests (survivors re-checked against the full suite):

| Module | Mutants | Killed | Survived | Timeout | Score |
|---|---|---|---|---|---|
| solver/constraint.py | 9 | 9 | 0 | 0 | 100.0% |
| solver/rules.py | 54 | 52 | 2 | 0 | 96.3% |
| solver/enumeration.py | 96 | 87 | 8 | 1 | 91.7% |
| solver/probability.py | 24 | 16 | 8 | 0 | 66.7% |
| proof/checker.py | 106 | 101 | 4 | 1 | 96.2% |
| **Total** | **289** | **265** | **22** | **2** | **92.4%** |

After adding `tests/solver/test_mutation_gaps.py` and
`tests/proof/test_checker_edges.py`:

| Module | Mutants | Killed | Survived | Timeout | Score |
|---|---|---|---|---|---|
| solver/constraint.py | 9 | 9 | 0 | 0 | 100.0% |
| solver/rules.py | 54 | 52 | 2 | 0 | 96.3% |
| solver/enumeration.py | 96 | 93 | 2 | 1 | 97.9% |
| solver/probability.py | 24 | 21 | 3 | 0 | 87.5% |
| proof/checker.py | 106 | 103 | 2 | 1 | 98.1% |
| **Total** | **289** | **278** | **9** | **2** | **96.9%** |

All 9 remaining survivors are equivalent mutants (below), so every
non-equivalent mutant is now killed.

## What the survivors revealed

No bug was found in the code itself. The 13 non-equivalent survivors
were gaps in the tests:

| Mutant | What was untested | Now tested by |
|---|---|---|
| `enumeration.py:84`, `min` → `max` (×2) | Regions must be ordered by their smallest cell. Proofs and golden boards depend on this order, but no test distinguished it from similar orderings. | `test_regions_are_ordered_by_their_smallest_cell` |
| `enumeration.py:128`, `:132` (×2) | `RegionTable.nodes` (search nodes visited) was never checked. | `test_enumeration_counts_search_nodes` |
| `enumeration.py:312`, `+` → `-` | Convolution with colliding totals: the exact-probability maths had no direct test, and the brute-force property test rarely produced collisions. | `test_convolution_accumulates_colliding_totals`, `test_combine_with_colliding_region_totals_matches_brute_force` |
| `probability.py:29`, `raise` → `pass` | `entropy(nan)` returned NaN instead of raising. Other out-of-range values happened to fail inside `log2` anyway. | `test_entropy_rejects_nan` |
| `probability.py:59`, `0` → `1` | An unavailable result must report `model_count == 0`. | `test_cap_applies_to_the_largest_of_several_regions` |
| `probability.py:131`, `max` → `min` and default `0` → `1` | The cap must apply to the *largest* of several regions, and a state with no regions reports size 0. Existing tests had a single region. | `test_cap_applies_to_the_largest_of_several_regions`, `test_no_regions_reports_size_zero` |
| `probability.py:132`, `>` → `>=` | A region exactly at the cap must still be enumerated. | `test_a_region_exactly_at_the_cap_is_enumerated` |
| `checker.py:37`, `<` → `<=` | A first click one past the grid must give a `ProofError`, not crash with `IndexError`. | `test_first_click_just_past_the_grid_is_rejected_cleanly` |
| `checker.py:96`, `<=` → `<` | A premise that names every neighbor of its source is valid. Under the mutant the checker would reject valid proofs. Generated proofs rarely contain such a premise, so nothing noticed. | `test_premise_may_cover_every_neighbor_of_its_source` |

The most important gaps were the convolution (core probability maths)
and the checker's premise check (a false rejection there would block
valid boards from being published).

## Equivalent mutants (remaining survivors)

These change no observable behavior, so no test can kill them:

| Mutant | Why it is equivalent |
|---|---|
| `rules.py:74`, `continue` → `pass` | Applies to an empty side; adding an empty set to `safe` or `mines` changes nothing. |
| `rules.py:101`, `j > i` → `j >= i` | Also pairs a constraint with itself, which has no exclusive cells and never yields a step. |
| `enumeration.py:181`, `min` → `max` | Changes the backtracking start cell: search order and speed only. Counts are identical. |
| `enumeration.py:196`, cache size 4096 → 4097 | A tuning constant. |
| `probability.py:60`, `:61`, defaults `0` → `1` | `region_count` and `largest_region` are always passed explicitly. |
| `probability.py:107`, default cap 40 → 41 | A tuning constant. |
| `checker.py:168`, `&` → `\|` | Merges all premises into one component. Results stay exact, only slower. |
| `checker.py:195`, open-cell count doubled | Weakens pruning only; leaves are still checked exactly. |

## Results: game and difficulty modules

Added on 2026-12-16. Before the new tests:

| Module | Mutants | Killed | Survived | Timeout | Score |
|---|---|---|---|---|---|
| game/replay.py | 91 | 83 | 8 | 0 | 91.2% |
| game/stats.py | 95 | 83 | 12 | 0 | 87.4% |
| game/save.py | 16 | 14 | 2 | 0 | 87.5% |
| generator/difficulty.py | 51 | 48 | 3 | 0 | 94.1% |
| **Total** | **253** | **228** | **25** | **0** | **90.1%** |

After:

| Module | Mutants | Killed | Survived | Timeout | Score |
|---|---|---|---|---|---|
| game/replay.py | 91 | 87 | 4 | 0 | 95.6% |
| game/stats.py | 95 | 92 | 3 | 0 | 96.8% |
| game/save.py | 16 | 15 | 1 | 0 | 93.8% |
| generator/difficulty.py | 51 | 51 | 0 | 0 | 100.0% |
| **Total** | **253** | **245** | **8** | **0** | **96.8%** |

No bug was found in the code. The 17 non-equivalent survivors were test
gaps:

| Mutant | What was untested |
|---|---|
| `replay.py:166`, `max` → `min` | A move's risk is that of its worst target. |
| `replay.py:202` (×3) | The suggested cell is the safe one nearest the move. |
| `stats.py:37`, version 1 → 2 | Existing statistics files must keep loading. |
| `stats.py:38`, limit 10 → 11 | The number of recent times kept. |
| `stats.py:60`, `0` → `1` | New statistics start at zero. |
| `stats.py:105`, `raise` → `pass` | A numeric string was accepted as a best time. |
| `stats.py:173`, `<` → `<=` | Equaling the best time is not a new best. |
| `stats.py:182`, `False` → `True` | An unassisted record says so. |
| `stats.py:215`, `raise` → `pass` | An unknown version with valid contents must be rejected. |
| `stats.py:276`, `True` → `False` | Saving creates more than one missing directory. |
| `stats.py:304`, `False` → `True` | A new recorder is not assisted. |
| `save.py:133`, `raise` → `pass` | A layout mismatch must not be reported as a malformed save. |
| `difficulty.py:48` (×3) | Per-tier step counts start at zero. |

Equivalent mutants (remaining survivors):

| Mutant | Why it is equivalent |
|---|---|
| `replay.py:102`–`105`, defaults `0` → `1` | `summarize` always passes these fields. |
| `stats.py:280`, `save.py:74`, indent `1` → `2` | Whitespace only. |
| `stats.py:283`, `missing_ok` flipped | The temporary file exists whenever this runs. |
| `stats.py:305`, `False` → `True` | With no game yet nothing reads it, and `start` resets it. |

## Baseline run (2026-12-21)

The first run for `tools/mutation_baseline.json` (593 mutants; the
total score is about 96%). The solver and checker modules had exactly
the equivalent survivors listed above. The game and difficulty modules
had grown since their triage, and 8 survivors there were new. They are
now triaged, and the baseline is recorded again.

Test gaps, now killed:

| Mutant | What was untested | Now tested by |
|---|---|---|
| `replay.py:404`, unary minus removed | A loss is judged by the last move, not the second; the tests had only two moves. | `test_click_summary_compares_with_the_minimum` (a flag before the losing click) |
| `stats.py:210`, `False` → `True` | Only a timed win sets a best; a loss, an abandoned game or a win without a time does not. | `test_only_a_timed_win_sets_a_best` |
| `stats.py:260`, `raise` → `pass` | The wrong-version test data had no `stamp`, so it failed with a `KeyError` anyway. | `test_only_the_current_version_loads` |
| `stats.py:371`, `False` → `True` | A new recorder has recorded nothing (`recorded`, read by the session, is newer than the earlier triage). | `test_new_statistics_start_at_zero` |
| `difficulty.py:80`, `True` → `False` | A short list of counts is refused, not truncated (`zip(strict=True)`). | `test_difficulty_maxima` |

Equivalent mutants (allowed by the baseline):

| Mutant | Why it is equivalent |
|---|---|
| `replay.py:114`–`117`, defaults `0` → `1` | `summarize` always passes these fields. |
| `stats.py:170`, `and` → `or` | A record has a level exactly when its mode is a level mode (`StatsRecorder.start` and `record_abandoned` keep that), so both tests agree; the second only narrows the type. |
| `stats.py:326`, `save.py:62`, indent `1` → `2` | Whitespace only. |
| `stats.py:370`, `False` → `True` | `_misclick` is read only for a started game, and `start` resets it. |
| `stats.py:625`, `False` → `True` | The default is used only by `record_abandoned`, and only a loss keeps the mark. |
