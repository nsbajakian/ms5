# Progress files

Each phase of `docs/feature_plan.md` keeps `phase-<n>.md` here, on its own
branch, so that work survives an agent being stopped by usage limits.

Update the file before starting each step and after finishing it, and
commit after each step (small WIP commits are fine). A fresh agent must
be able to continue from the file alone.

Template:

```markdown
# Phase <n>: <name>

Status: in progress | blocked | ready for review
Updated: <YYYY-MM-DD HH:MM>
Branch / worktree: <branch> at <path>

## Done
- <step> (<commit hash>)

## Current step
<what, and how far it got; uncommitted state if any>

## Next
1. <step>

## Decisions
- <decision and why>

## Open questions
- <question for the integrator>

## Last CI
<command, pass/fail; failing output verbatim>
```

Each file is deleted when its phase merges; its decisions move to
`overall_plan.md`.
