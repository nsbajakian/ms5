
# Proof-First Minesweeper Generator Architecture

## Goal

Generate boards by constructing a valid deduction proof first, then realizing a minefield that exactly matches that proof.

The board is the output of the proof, not the source of the proof.

---

# Core Principle

Traditional approach:

```text
board
  ->
solver
  ->
proof
```

Proof-first approach:

```text
proof
  ->
constraints
  ->
mine placement
  ->
board
```

Generation succeeds only if every proof step can be realized as an actual Minesweeper position.

---

# Phase 1: Build a Minimal Solver

Create a small trusted solver consisting only of:

- Exact constraint propagation
- Subset rule
- Overlap rule
- Frontier model enumeration

No:

- CDCL
- Clause learning
- Nogoods
- Heuristics
- Probability logic

Files:

```text
solver/
    constraints.py
    frontier.py
    enumeration.py
    deduction.py
```

Requirement:

```text
Deterministic
Stateless
Exhaustively testable
```

---

# Phase 2: Define Proof Objects

Represent deductions explicitly.

```python
@dataclass
class ProofStep:
    rule: str
    inputs: list[int]
    outputs: list[int]
```

Examples:

```text
Step 1:
{A,B,C}=0
=> A safe

Step 2:
{D,E}=2
=> D mine
=> E mine
```

Store an ordered proof sequence.

```python
Proof
 ├─ Step 1
 ├─ Step 2
 ├─ Step 3
 └─ ...
```

---

# Phase 3: Build a Proof State

Maintain generation state independently of any actual board.

```python
@dataclass
class ProofState:
    frontier
    constraints
    forced_safe
    forced_mines
    unresolved
```

The proof state is the primary object.

No board exists yet.

---

# Phase 4: Construct Valid Proof Growth Rules

Generator repeatedly applies proof-expansion templates.

Examples:

```text
Zero Rule

{A,B,C}=0
```

```text
Full Rule

{A,B,C}=3
```

```text
Subset Rule

{A,B}=1
{A,B,C}=1
=> C safe
```

```text
Overlap Rule

{A,B,C}=2
{B,C,D}=1
=> A mine
=> D safe
```

Allowed actions:

```text
Add clue relationship
Add frontier cells
Derive new forced cells
Expand proof graph
```

Forbidden actions:

```text
Randomly place mines
Guess
Backsolve boards
```

---

# Phase 5: Validate Every Expansion

After each newly added proof step:

```python
enumerate_models(...)
```

Verify:

```text
At least one model exists
```

and optionally:

```text
Target forced deductions still exist
```

Reject invalid branches immediately.

---

# Phase 6: Complete Proof

Continue expansion until goals are satisfied.

Example targets:

```text
Opening > 50 cells

or

Forced deductions > 100

or

Entire board solvable
```

Output:

```python
CompletedProof
```

---

# Phase 7: Realize the Proof

Convert proof constraints into an actual mine assignment.

Input:

```python
Proof
```

Output:

```python
Minefield
```

Requirements:

```text
All proof constraints satisfied
Exact mine count satisfied
First-click area safe
```

Implementation:

```text
Constraint realization
+
Model enumeration
+
Mine count balancing
```

At this stage mines are being placed for the first time.

---

# Phase 8: Construct Board

Generate clues.

```python
clues = compute_clues(mines)
```

Result:

```text
Actual playable board
```

---

# Phase 9: Verification

Run the solver against the finished board.

Verify:

```text
All proof steps occur
No contradiction
Exact mine count
First click safe
Board solvable
```

Failure:

```text
Generator bug
```

Not:

```text
Board rejected
```

A proof-first generator should almost never rely on retries.

---

# Suggested Project Structure

```text
board/
    generation.py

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
    proof_state.py
    proof_step.py
    proof_generator.py

solver/
    decomposition/
    enumeration/
    models/
    normalization/
```

---

# Milestones

## M1

Trusted frontier model enumerator.

## M2

ProofStep and ProofState infrastructure.

## M3

Generate proofs using only zero/full deductions.

## M4

Add subset-rule proof construction.

## M5

Add overlap-rule proof construction.

## M6

Realize proof into exact mine placements.

## M7

Support exact global mine counts.

## M8

Generate fully solvable boards.

## M9

Generate difficult boards by targeting:

- proof depth
- deduction count
- frontier size
- branching complexity

without introducing guesses.

---

# Design Rule

Never generate:

```text
constraints -> hope board exists
```

Never generate:

```text
board -> certify afterward
```

Always generate:

```text
proof
  ->
realization
  ->
board
```

The proof is the source of truth and the board is merely a realization of that proof.
