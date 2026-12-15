
# Minesweeper 4.0 Master Plan
### Proof-First, No-Guess, Fully Featured Minesweeper

---

# Vision

Create a modern Minesweeper implementation where:

- Every generated board is intentionally constructed.
- No board is created randomly and certified afterward.
- Every solvable board has an explicit proof of solvability.
- The solver, generator, probability engine, UI, analytics, and testing systems all share the same mathematical foundation.
- Exact global mine count is respected.
- First click is guaranteed safe.
- Difficulty is controlled by proof complexity, not randomness.

---

# Core Design Philosophy

Current generators typically do:

```text
Generate board
    ->
Try to solve board
    ->
Accept or reject
```

The new system does:

```text
Construct proof
    ->
Realize proof as mines
    ->
Compute clues
    ->
Verify proof
    ->
Publish board
```

The proof becomes the source of truth.

The minefield becomes a realization of that proof.

---

# High-Level Architecture

```text
project/

    board/
    generator/
    solver/
    probability/
    ui/
    analytics/
    tests/
```

---

# System Layers

```text
UI
 |
Gameplay
 |
Probability Engine
 |
Solver
 |
Proof System
 |
Generator
 |
Mine Realizer
```

All components consume the same constraint framework.

---

# Generator Architecture

## Phase 1: Proof Construction

The generator creates deduction sequences.

Example:

```text
Step 1:
A B C = 0

Step 2:
D E = 2

Step 3:
Subset deduction

Step 4:
Overlap deduction
```

Output:

```python
Proof
```

No board exists yet.

---

## Phase 2: Proof Expansion

Add valid proof steps until targets are reached.

Possible targets:

```text
proof_depth
deduction_count
forced_cells
opened_cells
difficulty_score
```

Output:

```python
CompletedProof
```

---

## Phase 3: Mine Realization

Convert proof constraints into a legal mine layout.

Requirements:

```text
Exact mine count
First click opening
No contradictions
Constraint completeness
```

Output:

```python
MineLayout
```

---

## Phase 4: Board Creation

Generate clues from mine locations.

```text
MineLayout
    ->
Clues
    ->
Board
```

---

## Phase 5: Verification

Solver replays the proof.

Must verify:

```text
All deductions valid
No contradictions
Mine count correct
Board solvable
```

A failure is a generator bug.

Not a normal generation outcome.

---

# Generator Modules

```text

generator/
    construction/
        board_construction.py
        opening_constraints.py

    expansion/
        branching_factor.py
        difficulty_targets.py
        proof_expander.py
        proof_expansion_strategy.py
        proof_objectives.py

    realization/
        proof_realizer.py
        global_mine_realizer.py

    rules/
        proof_builder.py
        proof_templates.py

    verification/
        board_verifier.py

    proof.py
    proof_generator.py
    proof_state.py
    proof_step.py

```

---

# Proof System

## ProofStep

```python
@dataclass
class ProofStep:
    rule: str
    inputs: tuple[int, ...]
    outputs: tuple[int, ...]
```

---

## Proof Object

```python
@dataclass
class Proof:
    steps: list[ProofStep]
```

---

## Supported Rules

### Fundamental Rules

```text
Zero
Full
```

### Set Logic

```text
Subset
Overlap
```

### Frontier Logic

```text
Forced Mine
Forced Safe
```

### Enumeration

```text
Unique Model
Model Elimination
```

### Advanced

```text
Region Decomposition
Global Mine Count
Component Combination
```

---

# Solver Architecture

The solver becomes a replay engine.

Goal:

```text
Validate proofs.
Solve boards.
Provide probability analysis.
```

---

## Solver Levels

### L0

```text
Zero Rule
Full Rule
```

---

### L1

```text
Subset Rule
Overlap Rule
```

---

### L2

```text
Region Enumeration
```

---

### L3

```text
Global Mine Count Integration
```

---

### L4

```text
Full Exact Frontier Enumeration
```

---

### L5 (Optional)

```text
SAT/CDCL Layer
```

Not required for generation.

Only for experimentation.

---

# Remove Synthetic Generation

Completely remove:

```text
build_best_proof()

build_seed_constraints()

build_constraint_family()

build_synthetic_frontier()

synthetic_to_constraints()
```

These create arbitrary constraint systems.

The new architecture should never invent constraints without proof intent.

---

# Model Enumeration

Replace CDCL-driven enumeration.

Use:

```text
Pure CSP Enumeration
```

Features:

```text
Constraint propagation
Region decomposition
Exact model enumeration
Caching
```

No:

```text
Nogoods
Clause learning
Backjumping
First-UIP
```

Generation should not depend on SAT-learning machinery.

---

# Probability Engine

Probability becomes a read-only consumer.

Never influences generation.

---

## Features

```text
Exact probabilities
Exact region statistics
Entropy maps
Mine likelihood maps
```

---

## UI Integration

Can render:

```text
Safe %
Mine %
Entropy
Forced deductions
```

---

# Difficulty System

Difficulty derives from proof metrics.

Not mine density.

---

## Metrics

```text
proof_depth
deduction_count
forced_cells
region_count
enumeration_steps
branching_factor

Definition:
Average number of valid proof-expansion candidates
available at each expansion step.
```

---

## Difficulty Levels

### Beginner

```text
Mostly Zero/Full
```

### Intermediate

```text
Subset deductions
```

### Advanced

```text
Overlap deductions
```

### Expert

```text
High overlap complexity
```

### Master

```text
Large proof depth
```

---

# Game Features

## Classic Play

```text
Left click
Right click
Chord click
Restart
```

---

## Probability Mode

```text
Exact probabilities
Safe percentages
Mine percentages
```

---

## Hint Mode

Provide:

```text
Safe move
Forced mine
Proof explanation
```

---

## Explain Move

Click any deduction.

Display:

```text
Constraint A
Constraint B
Rule Applied
Conclusion
```

Example:

```text
{A,B}=1

{A,B,C}=1

Therefore

C is safe
```

---

## Proof Viewer

Visual proof graph.

```text
Axioms
|
Subset
|
Overlap
|
Forced Cells
```

---

## Analysis Mode

Show:

```text
Region count
Entropy
Model count
Difficulty score
```

---

## Auto-Solver

Uses same solver stack.

Can:

```text
Step
Play automatically
Replay proof
```

---

# Analytics

Track generation statistics.

## Generator Metrics

```text
generation_time
proof_depth
proof_nodes
forced_moves
enumeration_calls
region_count
```

---

## Solver Metrics

```text
nodes_visited
models_enumerated
deductions_found
```

---

# Performance Strategy

## Enumeration

Use:

```text
Region decomposition
Constraint reduction
Normalization
Caching
```

---

## Realization

Use:

```text
Incremental realization
Proof-local solving
Exact mine balancing
```

---

## Acceleration

Optional:

```text
Numba
Bitmasks
Parallel region solving
```

---

# Save System

Store:

```python
BoardSave
```

Containing:

```text
Board
Mines
Shown
Flags
Timer
Difficulty
Proof ID
```

---

# Benchmark Suite

Measure:

```text
Generation speed
Proof complexity
Solver speed
Probability speed
```

---

# Documentation Standards

All production code must use Google-style docstrings.

## Scope

Required:

- Public functions
- Public methods
- Public classes
- Exception classes
- Properties
- Static methods
- Class methods

Exclusions:

- Test functions
- Test fixtures
- Constants
- Module-level configuration values
- __init__.py export declarations

## Google Docstring Format

Example:

```python
def realize(self) -> dict[int, bool]:
    """Generate a satisfying assignment.

    Returns:
        Mapping of variable IDs to mine assignments.

    Raises:
        UnrealizableProofError: No satisfying assignment exists.
    """
```


## Documentation Audit

Repository must contain:

tools/
    audit_docstrings.py

Audit requirements:

- Missing class docstrings
- Missing exception docstrings
- Missing function docstrings
- Missing method docstrings
- Missing property docstrings
- Missing Google-style Args sections
- Missing Google-style Returns sections
- Missing Google-style Raises sections

Validation rules:

- Class docstrings must be present.
- Function and method docstrings must be present.
- Summary line required.
- Args required when arguments exist.
- Returns required when a value is returned.
- Raises required when exceptions are intentionally raised.

Class docstrings are not required to contain a minimum number
of lines. A concise descriptive summary is sufficient.

Ignored:

- tests/
- __init__.py
- private helpers beginning with "_"

The audit must exit non-zero if any violation exists.

Google-style requirements are enforced through
tools/audit_docstrings.py.

The auditor is considered authoritative.

If project standards and auditor behavior disagree,
the auditor must be updated before milestone completion.


---

## Property Requirements

Properties must:

- Include a docstring.
- Include a Returns section.
- Not include an Args section.
- Document the value exposed by the property.

Constructor Requirements

Constructors must:

- Include a docstring.
- Include an Args section when constructor parameters exist.
- Not include a Returns section.

Class Requirements

Classes must:

- Include a descriptive docstring.
- Clearly communicate the purpose of the class.

Additional implementation details and responsibilities are optional.

Additional implementation details and responsibilities are encouraged but not required.

---

## Continuous Integration

The documentation audit must run before pytest.

Required CI sequence:

python tools/audit_docstrings.py
ruff check .
mypy .
pytest

Any documentation audit failure is a CI failure.

---


# Testing Strategy

## Unit Tests

Every rule independently validated.

```text
Zero
Full
Subset
Overlap
Enumeration
Realization
```

---

## Proof Tests

```text
Proof replay
Proof validity
Proof determinism
```

---

## Generator Tests

```text
Mine count exact
First click safe
No contradictions
Difficulty matches target
```

---

## Property Tests

Generate thousands of boards.

Verify:

```text
Proof valid
Board realizable
Mine count correct
No crashes
```

---

# Roadmap

## Current Status

### Completed Milestones

#### M1 — Trusted Constraint Framework ✅

Implemented:

- Variable
- Constraint
- ConstraintSystem
- Validation
- Normalization
- Canonicalization

Status:
Complete and fully tested.

---

#### M2 — Proof Infrastructure ✅

Implemented:

- ProofStep
- Proof
- ProofState

Status:
Complete and fully tested.

---

#### M3 — Zero/Full Proof Generation ✅

Implemented:

- Zero rule
- Full rule
- ProofBuilder
- Proof replay

Status:
Complete and fully tested.

---

#### M4 — Subset Rule Proof Construction ✅

Implemented:

- SubsetSafe deductions
- SubsetMine deductions
- Proof integration

Status:
Complete and fully tested.

---

#### M5 — Overlap Rule Proof Construction ✅

Implemented:

- OverlapSafe deductions
- OverlapMine deductions
- Proof integration

Status:
Complete and fully tested.

---

#### M6 — Proof Realization ✅

Implemented:

- ProofRealizer
- Exact satisfying-assignment generation
- Model enumeration
- Model counting

Status:
Complete and fully tested.

---

#### M7 — Exact Global Mine Counts ✅

Implemented:

- GlobalMineRealizer
- Exact mine-count filtering
- Count-constrained model enumeration
- Exact mine-count realization

Status:
Complete and fully tested.

---

#### M8 — Fully Solvable Board Construction ✅

Implemented:

- Board model
- Clue generation
- Assignment-to-board conversion
- Board solvability verification
- SolvableBoardGenerator
- End-to-end integration tests

Status:
Complete and fully tested.

---

Current Test Status

- 100% statement coverage
- 100% branch coverage
- End-to-end M8 integration tests
- Board-construction tests
- Clue-generation tests
- Realization tests
- Proof tests

---

#### M9 — Difficulty-Aware Proof Validation ✅

Implemented:
- ProofMetrics
- DifficultyTarget
- Difficulty levels
- Difficulty scoring
- ProofExpander
- Difficulty validation
- Overlap-complexity measurement
- Coverage-complete test suite

Status:
Complete and fully tested.

Notes:
M9 introduced proof-difficulty measurement and validation.

Active difficulty-driven proof construction was completed
in M11 using ProofObjectives, ProofExpansionStrategy,
and ProofExpander.

---

#### M10 — First-Click Safe Integration ✅

Implemented:
- OpeningArea
- OpeningPolicy
- Opening constraints
- Protected-cell realization
- Opening verification
- Generator integration
- Integration tests

Status:
Complete and fully tested.

Current Test Status:
- 98 tests passing
- 100% statement coverage
- 100% branch coverage

---

#### M11 — Active Difficulty Expansion ✅

Implemented:
- ProofObjectives
- ProofExpansionStrategy
- Active ProofExpander
- Branching-factor metrics
- Difficulty profiles
- Generator integration
- Realizability-gated expansion
- Deterministic difficulty targeting
- Full unit and integration coverage

Status:
Complete and fully tested.

Current Test Status:
- 110 tests passing
- 100% statement coverage
- 100% branch coverage
- Realizability verification enforced
- Difficulty-driven proof construction operational

Notes:
Current branching-factor measurement uses frontier size as a
lightweight approximation.

M12 is expected to replace this metric with the architectural definition of branching factor:
the average number of valid proof-expansion candidates available at each expansion step.

---

#### M12 — Advanced Frontier Enumeration ✅

Implemented:
- FrontierRegion
- RegionDecomposer
- ConstraintReducer
- EnumerationCache
- Constraint-system normalization pipeline
- Enumeration cache keys
- Architectural branching-factor measurement

Status:
Complete and fully tested.

Current Test Status:
- 123 tests passing
- 100% statement coverage
- 100% branch coverage
- Region decomposition tests
- Constraint reduction tests
- Enumeration cache tests
- Branching-factor tests

Notes:
M12 replaces the temporary frontier-size approximation introduced in M11 and establishes the infrastructure required for exact probability computation in M13.

---

#### M13 — Probability Engine ✅

Implemented:
- ProbabilityEngine
- ProbabilityResult
- RegionStatistics
- Entropy calculation
- Exact probability enumeration
- Global-mine-count-aware probability analysis
- Forced-cell detection
- Enumeration-cache integration
- Probability validation
- Full probability test suite
- Probability integration tests

Status:
Complete and fully tested.

Current Test Status:
- 158 tests passing
- 100% statement coverage
- 100% branch coverage
- Probability integration tests
- Cache integration tests
- Entropy validation tests
- Region-analysis tests
- Forced-cell detection tests

Notes:

Probability remains a read-only consumer of existing enumeration infrastructure.

Probability does not influence:

- proof construction
- proof expansion
- proof realization
- board generation

Probability results are derived exclusively from exact model enumeration.

All M1–M13 tests pass.

Coverage remains at:

- 100% statement coverage
- 100% branch coverage

---

#### M13.5 — Architecture Consolidation ✅

Implemented:
- Solver-owned enumeration infrastructure.
- Solver-owned region decomposition, normalization, and caching.
- Generator reorganization into:
  - construction
  - expansion
  - realization
  - rules
  - verification
- Analysis package introduction.
- Public package APIs.
- Dependency-boundary validation.
- Architecture validation tests.
- Test hierarchy aligned with package structure.
- Repository-wide Black formatting enforcement.

Architecture:

project/
    analysis/
    board/
    generator/
        construction/
        expansion/
        realization/
        rules/
        verification/
    probability/
    solver/
        decomposition/
        enumeration/
        models/
        normalization/
    tests/
    tools/

Status:
Complete and fully tested.

Verification:
- Docstring audit passing.
- Black clean.
- Ruff clean.
- mypy clean.
- Import validation passing.
- Architecture validation passing.
- Dependency-boundary validation passing.
- 100% statement coverage.
- 100% branch coverage.

Notes:
- Solver owns enumeration functionality.
- Probability consumes solver infrastructure.
- Realizers remain separate public APIs while sharing the same
  solver-owned enumeration foundation.
- No behavioral changes were introduced during refactoring.


#### M14 — Explanation System ✅

Implemented:
- ExplanationStep
- ProofExplanation
- ExplanationBuilder
- Proof-to-explanation conversion
- Rule-specific explanation generation
- Explanation validation
- ExplanationFormatter
- ExplanationContext
- Public explanation APIs
- Explanation architecture validation
- Explanation import validation
- Dependency-boundary enforcement
- Explanation integration test suite

Status:
Complete and fully tested.

Current Test Status:
- All M1–M14 tests passing
- 100% statement coverage
- 100% branch coverage
- Architecture validation passing
- Dependency-boundary validation passing
- Import validation passing
- Docstring audit passing
- Black clean
- Ruff clean
- mypy clean

Notes:

Explanation remains a read-only consumer of existing proof infrastructure.

Explanation generation does not:

- introduce solver behavior
- introduce deduction logic
- modify proof generation
- modify proof expansion
- modify realization behavior
- modify probability behavior

Explanation objects preserve proof ordering and provide a human-readable projection of existing deductions.

Architecture preserves M13.5 ownership boundaries:

- Analysis does not depend on Probability.
- Explanation modules do not depend on Solver.
- Explanation modules do not depend on Board.
- Explanation modules do not depend on Probability.

All M14 acceptance criteria (AC14.1–AC14.8) are satisfied.



#### M15 — Proof Visualization ✅

Implemented:

- ProofNode
- ProofEdge
- ProofGraph
- ProofGraphBuilder
- Deterministic graph serialization
- Immediate-provenance dependency tracking
- ProofGraphMetrics
- ProofGraphAnalyzer
- RuleAggregation
- RuleSequenceSummary
- ExpansionTreeProjection
- ExplanationGraphNode
- ExplanationGraphMapper
- Visualization architecture validation
- Visualization import validation
- Dependency-boundary enforcement
- Proof-graph integration test suite

Status:
Complete and fully tested.

Current Test Status:
- All M1–M15 tests passing
- 276 tests passing
- 100% statement coverage
- 100% branch coverage
- Architecture validation passing
- Dependency-boundary validation passing
- Import validation passing
- Docstring audit passing
- Black clean
- Ruff clean
- mypy clean

Notes:

Proof visualization remains a strictly read-only analysis layer.

Visualization consumes:

- Proof
- ProofStep
- ProofExplanation
- ExplanationStep
- ProofMetrics

Visualization does not:

- perform deductions
- modify proofs
- invoke proof expansion
- invoke realization logic
- invoke probability analysis
- modify generator state
- modify solver state
- modify board state

Dependency graphs are derived exclusively from
ProofStep.inputs and ProofStep.outputs.

Graph dependencies represent immediate variable
provenance:

- consumers depend on the most recent producer
- transitive closure edges are not emitted
- dependency graphs remain deterministic
- graph construction remains read-only

Visualization architecture preserves M13.5 ownership
boundaries:

- Analysis does not depend on Probability.
- Analysis does not depend on Board.
- Analysis does not depend on generator.realization.
- Analysis does not depend on solver.enumeration.

M15 introduces no:

- solving behavior
- generation behavior
- realization behavior
- probability behavior
- gameplay behavior

All M15 acceptance criteria (AC15.1–AC15.6) are satisfied.

---

#### M16 — Production Optimization

Goal:

Improve generation, realization, enumeration, analysis, and
verification performance without changing behavior.

M16 is a performance milestone, not a feature milestone.

No new deduction rules.
No new proof semantics.
No new probability semantics.
No gameplay changes.

The objective is to make existing functionality scale to larger
boards, deeper proofs, and more complex frontier structures while
preserving exact correctness.

Success Criteria:

- M1–M15 behavior remains unchanged.
- All existing tests continue to pass.
- Exact determinism is preserved.
- Exact probabilities are preserved.
- Exact mine counts are preserved.
- Proof realizability guarantees are preserved.
- Proof replay remains unchanged.
- Coverage remains at:
  - 100% statement coverage
  - 100% branch coverage

---

##### Phase 1 — Benchmark Infrastructure

Implement:

- BenchmarkResult
- BenchmarkSuite
- GenerationBenchmark
- EnumerationBenchmark
- ProbabilityBenchmark

New package:

analytics/
    benchmark_result.py
    benchmark_suite.py

Measurements:

- generation_time_ms
- realization_time_ms
- enumeration_time_ms
- probability_time_ms
- model_count
- proof_depth
- frontier_size

Acceptance Criteria

AC16.1.1
Benchmark runs are deterministic.

AC16.1.2
Benchmark results are immutable.

AC16.1.3
Benchmark execution is isolated from production behavior.

AC16.1.4
Benchmark suite measures generation timing.

AC16.1.5
Benchmark suite measures realization timing.

AC16.1.6
Benchmark suite measures enumeration timing.

AC16.1.7
Benchmark suite measures probability timing.

AC16.1.8
Benchmark tests achieve 100% statement coverage.

AC16.1.9
Benchmark tests achieve 100% branch coverage.

---

##### Phase 2 — Enumeration Profiling

Implement:

- Enumerator instrumentation
- Model-count statistics
- Region-size statistics
- Cache-hit statistics

New package:

solver/
    profiling/

Metrics:

- model_count
- branch_count
- cache_hits
- cache_misses
- region_count

Acceptance Criteria

AC16.2.1
Enumeration profiling is read-only.

AC16.2.2
Profiling does not alter enumerator output.

AC16.2.3
Profiling output is deterministic.

AC16.2.4
Profiling captures cache-hit rate.

AC16.2.5
Profiling captures cache-miss rate.

AC16.2.6
Profiling captures region statistics.

---

##### Phase 3 — Incremental Realization

Implement:

- IncrementalProofRealizer
- IncrementalGlobalMineRealizer

Optimization:

Avoid rebuilding realization state from scratch when only a small
number of constraints change.

Acceptance Criteria

AC16.3.1
Incremental realization produces identical assignments.

AC16.3.2
Incremental realization produces identical model counts.

AC16.3.3
Incremental realization preserves exact mine counts.

AC16.3.4
Incremental realization preserves protected-cell guarantees.

AC16.3.5
Existing realization tests continue to pass unchanged.

---

##### Phase 4 — Enumeration Cache Enhancements

Extend:

- EnumerationCache
- EnumerationKey

Implement:

- model-cache statistics
- bounded cache policies
- cache invalidation tests

Acceptance Criteria

AC16.4.1
Cache keys remain deterministic.

AC16.4.2
Cached and uncached enumeration produce identical results.

AC16.4.3
Cache does not affect solver correctness.

AC16.4.4
Cache statistics are exposed for analytics.

AC16.4.5
Cache tests remain coverage-complete.

---

##### Phase 5 — Region-Level Parallel Enumeration

Implement optional parallel execution for independent regions.

Requirements:

- region decomposition remains solver-owned
- parallelism operates only across independent regions
- deterministic output ordering is preserved

Acceptance Criteria

AC16.5.1
Parallel enumeration returns identical models.

AC16.5.2
Parallel enumeration returns identical model counts.

AC16.5.3
Parallel enumeration returns identical probabilities.

AC16.5.4
Output ordering remains deterministic.

AC16.5.5
Single-thread and parallel modes produce equal results.

AC16.5.6
Parallel execution remains optional.

---

##### Phase 6 — Large-Board Scalability

Add benchmark scenarios:

- 16x16
- 24x24
- 30x16
- 40x20

Measure:

- generation
- realization
- verification
- probability

Acceptance Criteria

AC16.6.1
Large-board benchmarks execute successfully.

AC16.6.2
No behavioral divergence occurs.

AC16.6.3
Generation remains deterministic.

AC16.6.4
Verification remains deterministic.

AC16.6.5
Probability remains deterministic.

---

##### Phase 7 — Visualization Optimization

Optimize M15 visualization infrastructure.

Targets:

- ProofGraphBuilder
- ProofGraphAnalyzer
- ExplanationGraphMapper

Requirements:

- no visualization semantics change
- no public API changes

Acceptance Criteria

AC16.7.1
Graph output remains identical.

AC16.7.2
Serialization remains identical.

AC16.7.3
Explanation mappings remain identical.

AC16.7.4
Visualization remains read-only.

---

##### Phase 8 — Hardening

Implement:

- performance regression tests
- benchmark baselines
- architecture validation
- dependency validation

Acceptance Criteria

AC16.8.1
All M1–M16 tests pass.

AC16.8.2
Import validation passes.

AC16.8.3
Architecture validation passes.

AC16.8.4
Dependency-boundary validation passes.

AC16.8.5
Docstring audit passes.

AC16.8.6
Black passes.

AC16.8.7
Ruff passes.

AC16.8.8
mypy passes.

AC16.8.9
100% statement coverage maintained.

AC16.8.10
100% branch coverage maintained.

AC16.8.11
Performance benchmarks are reproducible.

AC16.8.12
No behavioral regressions are introduced.

Status:
Planned.

Dependencies:
Requires completion of M15.

Risk Level:
Low.

Architectural Notes:

- M16 introduces optimization only.
- M16 introduces no new deduction rules.
- M16 introduces no new probability behavior.
- M16 introduces no new realization behavior.
- M16 introduces no gameplay behavior.
- M16 preserves all M13.5 ownership boundaries.
- Solver remains the owner of enumeration.
- Probability remains a read-only consumer.
- Analysis remains a read-only consumer.
- Generator remains proof-first.



# Non-Negotiable Rules

Never:

```text
Generate a board and hope it is solvable.
```

Never:

```text
Generate random constraints and hope they realize.
```

Never:

```text
Require certification loops to determine validity.
```

Always:

```text
Proof
    ->
Realization
    ->
Board
```

The proof is the product.

The minefield is merely an implementation detail of that proof.
