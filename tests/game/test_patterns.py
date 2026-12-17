"""The pattern library, checked against the solver."""

from __future__ import annotations

import pytest

from game.patterns import PATTERNS, Pattern, parse, patterns_for
from game.positions import deductions
from game.skills import proving_rule
from solver import RULE_TIERS, Rule, Solver, Tier


@pytest.mark.parametrize("pattern", PATTERNS, ids=lambda p: p.name)
def test_the_rule_proves_the_conclusion(pattern: Pattern) -> None:
    tier = RULE_TIERS[pattern.rule]
    proof = deductions(pattern.position, Solver(max_tier=tier))
    assert pattern.safe <= proof.safe
    assert pattern.mines <= proof.mines
    state = pattern.position.state()
    assert proving_rule(state, pattern.conclusion, Solver()) is pattern.rule


@pytest.mark.parametrize(
    "pattern",
    [p for p in PATTERNS if RULE_TIERS[p.rule] > Tier.T0],
    ids=lambda p: p.name,
)
def test_the_rules_below_do_not(pattern: Pattern) -> None:
    below = Solver(max_tier=Tier(RULE_TIERS[pattern.rule] - 1))
    proof = deductions(pattern.position, below)
    assert not pattern.conclusion <= proof.safe | proof.mines


def test_every_rule_has_patterns_and_names_are_unique() -> None:
    assert all(patterns_for(rule) for rule in Rule)
    assert sum(len(patterns_for(rule)) for rule in Rule) == len(PATTERNS)
    assert len({p.name for p in PATTERNS}) == len(PATTERNS)


def test_a_conclusion_is_hidden_and_split() -> None:
    for pattern in PATTERNS:
        assert pattern.conclusion <= pattern.position.hidden
        assert pattern.mines <= pattern.position.board.mines
        assert not pattern.safe & pattern.position.board.mines


def test_parsing_a_pattern() -> None:
    pattern = parse("p", Rule.FULL, "why", ("m .", "1 1"))
    assert pattern.mines == {0}
    assert pattern.safe == frozenset()
    assert pattern.position.opened == {2, 3}
    assert pattern.position.board.mines == {0}


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ((), "same length"),
        (("",), "same length"),
        (("m .", "1"), "same length"),
        (("m x", "1 1"), "unknown symbol"),
        (("m .", "2 1"), "should be a 1"),
        (("m . .", "1 1 0"), "open 0 touches"),
        (("* .", "1 1"), "concludes nothing"),
    ],
)
def test_bad_patterns_are_refused(rows: tuple[str, ...], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse("p", Rule.FULL, "why", rows)
