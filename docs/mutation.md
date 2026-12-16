# Mutation testing

Coverage shows which lines the tests run, not whether the tests would
notice those lines being wrong. Mutation testing checks the second: it
makes one small change to the code (a *mutant*), runs the tests, and
expects a failure. A mutant that survives points at behaviour no test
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

It is not part of CI. A full run is 289 mutants, about 10 minutes on 8
cores, far longer than the rest of CI combined. Run it after changing
the solver, the enumeration or the checker.

Targets: `solver/constraint.py`, `solver/rules.py`,
`solver/enumeration.py`, `solver/probability.py`, `proof/checker.py`.
`solver/fast.py` is not mutated: it is compiled by Numba, and its
behaviour is already pinned by the parity tests against the Python
solver.

## Results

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
| `checker.py:96`, `<=` → `<` | A premise that names every neighbour of its source is valid. Under the mutant the checker would reject valid proofs. Generated proofs rarely contain such a premise, so nothing noticed. | `test_premise_may_cover_every_neighbour_of_its_source` |

The most important gaps were the convolution (core probability maths)
and the checker's premise check (a false rejection there would block
valid boards from being published).

## Equivalent mutants (remaining survivors)

These change no observable behaviour, so no test can kill them:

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
