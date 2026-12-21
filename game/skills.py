"""Skill analysis: which deductions a player finds, misses and how fast.

Every recorded game with its moves is judged in the background by the
replay analysis (``game.replay``), and the result is stored in the
record's ``analysis``, so it survives pruning. A ``SkillReport`` holds,
per proof rule:

- ``found``: opening moves that were forced, credited to the rule that
  proves them (see ``proving_rule``); a move with several targets (a
  chord) is credited to the hardest of their rules.
- ``missed``: guesses made while a safe cell was provable, charged to
  the rule that proves the replay's suggestion (the safe cell of the
  easiest deduction nearest the guess), found the same way.
- ``seconds``: thinking time before the found moves, the gap on the
  game clock since the previous move.

The opening click and auto steps are not judged. ``guesses`` counts
every guess, ``blind`` those with no provable alternative, and
``unknown`` the moves too large to judge.

A *sitting* is the games recorded since the app started; its summary
is offered in the Game menu and shown once on quit. Totals and the
weakest rule use unassisted games only, since a hint can play a move.
"""

from __future__ import annotations

import queue
import threading
import traceback
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Final

from board import Board
from solver import (
    RULE_TIERS,
    KnowledgeState,
    ProbabilityEngine,
    Rule,
    Solver,
    SourceKind,
)

from .history import GameRecord, HistoryStore, ModeKind, Outcome
from .moves import NON_OPENING_KINDS, Move, MoveKind, opened_cells, without_marks
from .replay import ReplayAnalyzer, Verdict

SKILLS_VERSION: Final = 1
BACKLOG: Final = 50
RULE_ORDER: Final = {rule: index for index, rule in enumerate(Rule)}


@dataclass(frozen=True, slots=True)
class RuleResult:
    """How one rule went: moves found, deductions missed, thinking time."""

    found: int = 0
    missed: int = 0
    seconds: float = 0.0

    @property
    def mean_seconds(self) -> float | None:
        """Return the mean thinking time before a found move.

        Returns:
            Seconds, or None before any found move.
        """
        return self.seconds / self.found if self.found else None

    @property
    def miss_rate(self) -> float | None:
        """Return the share of chances to use the rule that were missed.

        Returns:
            Missed over found plus missed, or None with neither.
        """
        chances = self.found + self.missed
        return self.missed / chances if chances else None

    def __add__(self, other: RuleResult) -> RuleResult:
        """Add two results.

        Args:
            other: Another result.

        Returns:
            The sums.
        """
        return RuleResult(
            self.found + other.found,
            self.missed + other.missed,
            self.seconds + other.seconds,
        )


def _empty_rules() -> Mapping[Rule, RuleResult]:
    return MappingProxyType({})


@dataclass(frozen=True, slots=True)
class SkillReport:
    """Per-rule results and guess counts for one game or several.

    ``rules`` holds only the rules that occurred.
    """

    rules: Mapping[Rule, RuleResult] = field(default_factory=_empty_rules)
    guesses: int = 0
    blind: int = 0
    unknown: int = 0

    def __add__(self, other: SkillReport) -> SkillReport:
        """Add two reports.

        Args:
            other: Another report.

        Returns:
            Per-rule and total sums.
        """
        rules = dict(self.rules)
        for rule, result in other.rules.items():
            rules[rule] = rules.get(rule, RuleResult()) + result
        return SkillReport(
            MappingProxyType(dict(sorted(rules.items(), key=_rule_key))),
            self.guesses + other.guesses,
            self.blind + other.blind,
            self.unknown + other.unknown,
        )

    def to_json(self) -> dict[str, Any]:
        """Encode for a record's ``analysis``.

        Returns:
            JSON-ready mapping with a format version.
        """
        return {
            "version": SKILLS_VERSION,
            "rules": {
                rule.value: [r.found, r.missed, r.seconds]
                for rule, r in self.rules.items()
            },
            "guesses": self.guesses,
            "blind": self.blind,
            "unknown": self.unknown,
        }

    @classmethod
    def from_json(cls, data: Any) -> SkillReport:
        """Decode a report written by ``to_json``.

        Args:
            data: Decoded JSON.

        Returns:
            The report.

        Raises:
            ValueError: The data is not a supported report.
        """
        if not isinstance(data, dict) or data.get("version") != SKILLS_VERSION:
            raise ValueError("Unsupported skill report")
        if set(data) != {"version", "rules", "guesses", "blind", "unknown"}:
            raise ValueError("A skill report must have exactly the report fields")
        counts = [data["guesses"], data["blind"], data["unknown"]]
        rules = data["rules"]
        if not isinstance(rules, dict):
            raise ValueError("rules must be a mapping")
        decoded: dict[Rule, RuleResult] = {}
        for name, value in rules.items():
            if not isinstance(value, list) or len(value) != 3:
                raise ValueError("A rule result must be a list of three items")
            found, missed, seconds = value
            counts += [found, missed]
            if type(seconds) not in (int, float) or seconds < 0:
                raise ValueError("A rule's seconds must be a non-negative number")
            decoded[Rule(name)] = RuleResult(found, missed, float(seconds))
        if any(type(c) is not int or c < 0 for c in counts):
            raise ValueError("Counts must be non-negative integers")
        guesses, blind, unknown = counts[:3]
        return cls(MappingProxyType(decoded), guesses, blind, unknown)


def _rule_key(item: tuple[Rule, Any]) -> int:
    return RULE_ORDER[item[0]]


def _hardness(rule: Rule) -> tuple[int, int]:
    return RULE_TIERS[rule], RULE_ORDER[rule]


def report_of(record: GameRecord) -> SkillReport | None:
    """Return a record's skill report, if it has a valid one.

    Args:
        record: A history record.

    Returns:
        The report, or None when the record has none.
    """
    if record.analysis is None:
        return None
    try:
        return SkillReport.from_json(record.analysis)
    except ValueError:
        return None


def totals(records: Iterable[GameRecord]) -> SkillReport:
    """Add up the reports of unassisted games.

    Args:
        records: History records; those without a report are skipped.

    Returns:
        The combined report.
    """
    total = SkillReport()
    for record in records:
        report = report_of(record)
        if report is not None and not record.assisted:
            total += report
    return total


def weakest_rule(report: SkillReport) -> Rule | None:
    """Pick the rule missed most often, relative to its chances.

    Ties go to the rule with more misses, then to the easier rule.

    Args:
        report: Combined results.

    Returns:
        The rule, or None when nothing was missed.
    """
    missed = [(rule, r) for rule, r in report.rules.items() if r.missed]
    if not missed:
        return None

    def key(item: tuple[Rule, RuleResult]) -> tuple[float, int, tuple[int, int]]:
        rule, result = item
        rate = result.miss_rate
        assert rate is not None
        tier, order = _hardness(rule)
        return rate, result.missed, (-tier, -order)

    return max(missed, key=key)[0]


def proving_rule(
    state: KnowledgeState, targets: Iterable[int], solver: Solver
) -> Rule | None:
    """Find the rule a forced move needed.

    A cell is proven by the first solver step that decides it, and that
    step relies on the earlier steps that decided cells its premises
    no longer mention. The rule a cell needed is the step's own rule,
    unless the chain behind it reached a higher tier: in the 1-2-1
    pattern the safe middle cell is finally decided by Zero, but only
    after Subset found the mines, so it needed Subset.

    Args:
        state: What was known before the move (opened cells only).
        targets: Cells the move opened on purpose.
        solver: Solver whose steps prove the cells.

    Returns:
        The hardest rule over the targets' chains, or None if the solver
        decides some target nowhere.
    """
    unknown = state.unknown
    grid = state.grid
    decided: dict[int, Rule] = {}
    for step in solver.solve(state).steps:
        hardest = step.rule
        for premise in step.premises:
            if premise.source.kind is SourceKind.CLUE:
                before = unknown.intersection(grid.neighbors(premise.source.cell))
            else:
                before = unknown
            # A cell a premise dropped was decided by an earlier step.
            for cell in before - premise.cells:
                hardest = max(hardest, decided[cell], key=RULE_TIERS.__getitem__)
        for cell in step.conclusions:
            decided.setdefault(cell, hardest)
    rules = [decided.get(cell) for cell in targets]
    if any(rule is None for rule in rules):
        return None
    return max((rule for rule in rules if rule is not None), key=_hardness)


def analyze_game(
    board: Board,
    moves: Sequence[Move],
    *,
    solver: Solver | None = None,
    engine: ProbabilityEngine | None = None,
    canceled: Callable[[], bool] = lambda: False,
) -> SkillReport | None:
    """Judge a game's moves rule by rule.

    Args:
        board: The game's board.
        moves: Its timed moves, oldest first.
        solver: Solver for proofs; a default one if omitted.
        engine: Probability engine for the replay analysis; a default
            one if omitted.
        canceled: Checked before each move.

    Returns:
        The report, or None if canceled.
    """
    solver = solver if solver is not None else Solver()
    # Marks and notes are a scratchpad; the analyzer leaves them out too,
    # so its indexes count the same moves.
    moves = without_marks(moves)
    analyzer = ReplayAnalyzer(board, moves, engine, solver)
    rules: dict[Rule, RuleResult] = {}
    guesses = blind = unknown = judged = 0
    for item in analyzer.analyze_all(canceled):
        judged += 1
        move = item.move
        if move.kind in NON_OPENING_KINDS or move.kind is MoveKind.AUTO:
            continue
        if item.verdict is Verdict.UNKNOWN:
            unknown += 1
            continue
        if item.verdict is Verdict.OPENING:
            continue
        revealed = {
            cell: board.clue(cell) for cell in opened_cells(moves[: item.index])
        }
        state = KnowledgeState(board.grid, board.mine_count, revealed)
        if item.verdict is Verdict.GUESS:
            guesses += 1
            if item.suggestion is None:
                blind += 1
                continue
            cells: Sequence[int] = (item.suggestion.cell,)
            result = RuleResult(missed=1)
        else:
            cells = move.targets
            result = RuleResult(found=1, seconds=move.at - moves[item.index - 1].at)
        rule = proving_rule(state, cells, solver)
        if rule is not None:
            rules[rule] = rules.get(rule, RuleResult()) + result
    if judged < len(moves):
        return None
    ordered = dict(sorted(rules.items(), key=_rule_key))
    return SkillReport(MappingProxyType(ordered), guesses, blind, unknown)


def analyze_record(
    record: GameRecord,
    solver: Solver | None = None,
    canceled: Callable[[], bool] = lambda: False,
) -> SkillReport | None:
    """Judge a full record.

    Args:
        record: A history record.
        solver: Solver for proofs; a default one if omitted.
        canceled: Checked before each move.

    Returns:
        The report, or None for a pruned record or when canceled.
    """
    moves = record.judged_moves
    if record.board is None or moves is None:
        return None
    b = record.board
    board = Board(b.grid, frozenset(b.mines))
    # A misclick's losing move is a slip of the hand, not a missed rule.
    return analyze_game(board, moves, solver=solver, canceled=canceled)


def mode_label(record: GameRecord) -> str:
    """Name a record's mode for people.

    Args:
        record: A history record.

    Returns:
        ``Beginner`` for a level, ``Subset drill`` for a drill,
        ``Rung 3`` for a ladder rung, ``Custom: Spiral`` for a custom
        board, ``Beginner, no chording`` for a level played without
        chording and ``Beginner, hex`` for a level on a hex board.
    """
    if record.level is not None:
        return record.level.value.title()
    if record.mode.kind is ModeKind.NOCHORD:
        return f"{record.mode.name.title()}, no chording"
    if record.mode.kind is ModeKind.HEX:
        return f"{record.mode.name.title()}, hex"
    if record.mode.kind is ModeKind.DRILL:
        return f"{record.mode.name} drill"
    if record.mode.kind is ModeKind.CUSTOM:
        return f"Custom: {record.mode.name}"
    return f"Rung {record.mode.name}"


def _duration(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s" if minutes else f"{rest} s"


@dataclass(slots=True)
class Sitting:
    """The games recorded since the app started, and their reports.

    ``failed`` holds the ids of games whose analysis raised an error.
    """

    records: list[GameRecord] = field(default_factory=list)
    reports: dict[str, SkillReport] = field(default_factory=dict)
    failed: set[str] = field(default_factory=set)

    @property
    def pending(self) -> int:
        """Count the games still being analyzed.

        Returns:
            Full records with neither a report nor a failure.
        """
        return sum(
            1
            for r in self.records
            if r.full and r.id not in self.reports and r.id not in self.failed
        )

    def report(self) -> SkillReport:
        """Add up the reports of the sitting's unassisted games.

        Returns:
            The combined report.
        """
        total = SkillReport()
        for record in self.records:
            if not record.assisted and record.id in self.reports:
                total += self.reports[record.id]
        return total

    def text(self) -> str:
        """Describe the sitting in plain language.

        Returns:
            Several short lines for the summary window.
        """
        if not self.records:
            return "No games recorded yet in this sitting."
        played = sum(r.seconds for r in self.records)
        lines = [f"{_count(len(self.records), 'game')} in {_duration(played)} of play."]
        by_mode: dict[str, list[GameRecord]] = {}
        for record in self.records:
            by_mode.setdefault(mode_label(record), []).append(record)
        for label, records in by_mode.items():
            lines.append(f"{label}: {_mode_line(records)}")
        assisted = sum(r.assisted for r in self.records)
        if assisted:
            lines.append(f"Assisted: {assisted} (left out of the skills below).")
        lines += _skill_lines(self.report())
        if self.pending:
            lines.append(f"Still analyzing {_count(self.pending, 'game')}.")
        return "\n".join(lines)


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _mode_line(records: Sequence[GameRecord]) -> str:
    outcomes = [r.outcome for r in records]
    parts = [
        f"{outcomes.count(Outcome.WON)} won",
        f"{outcomes.count(Outcome.LOST)} lost",
    ]
    if Outcome.ABANDONED in outcomes:
        parts.append(f"{outcomes.count(Outcome.ABANDONED)} abandoned")
    wins = [r.seconds for r in records if r.outcome is Outcome.WON and not r.assisted]
    text = ", ".join(parts)
    if wins:
        text += f"; best {min(wins):.1f} s"
    return text


def _skill_lines(report: SkillReport) -> list[str]:
    if not report.rules and not report.guesses:
        return []
    lines = ["Deductions:"]
    for rule, result in report.rules.items():
        parts = [f"{result.found} found"]
        if result.missed:
            parts.append(f"{result.missed} missed")
        mean = result.mean_seconds
        if mean is not None:
            parts.append(f"{mean:.1f} s each")
        lines.append(f"  {rule.value}: {', '.join(parts)}")
    if report.guesses:
        lines.append(
            f"Guesses: {report.guesses}, {report.blind} with no provable alternative."
        )
    weakest = weakest_rule(report)
    if weakest is not None:
        result = report.rules[weakest]
        chances = result.found + result.missed
        lines.append(
            f"Weakest rule: {weakest.value} ({result.missed} of {chances} missed)."
        )
    return lines


_STOP: Final = object()
_BACKLOG: Final = object()


class SkillTracker:
    """Analyze recorded games on a worker thread and store the results.

    The worker only reads the history; results are written by ``poll``
    on the caller's thread, so they never race with an append. With
    ``background=False`` nothing runs until ``drain`` is called (for
    tests).
    """

    def __init__(
        self,
        store: HistoryStore,
        *,
        background: bool = True,
        backlog: int = BACKLOG,
        solver: Solver | None = None,
    ) -> None:
        """Start the worker.

        Args:
            store: The history the records live in.
            background: Run the worker on a daemon thread.
            backlog: Newest unanalyzed records picked up by ``resume``.
            solver: Solver for proofs; a default one if omitted.
        """
        self.store = store
        self.sitting = Sitting()
        self._backlog = backlog
        self._solver = solver if solver is not None else Solver()
        self._jobs: queue.Queue[object] = queue.Queue()
        self._results: queue.Queue[tuple[str, SkillReport | None]] = queue.Queue()
        self._stop = threading.Event()
        # Games of this sitting; the backlog leaves them to ``submit``.
        self._submitted: set[str] = set()
        self._thread: threading.Thread | None = None
        if background:
            self._thread = threading.Thread(
                target=self._run, name="skills", daemon=True
            )
            self._thread.start()

    def resume(self) -> None:
        """Queue the newest records that were never analyzed.

        A game whose analysis was cut short by quitting is picked up
        here on the next start.
        """
        self._jobs.put(_BACKLOG)

    def submit(self, record: GameRecord) -> None:
        """Add a just-recorded game to the sitting and analyze it.

        Args:
            record: The new record.
        """
        self.sitting.records.append(record)
        self._submitted.add(record.id)
        if record.full:
            self._jobs.put(record)

    def poll(self) -> int:
        """Store the results that are ready.

        Returns:
            How many results were stored.
        """
        count = 0
        while True:
            try:
                record_id, report = self._results.get_nowait()
            except queue.Empty:
                return count
            count += 1
            if record_id in self._submitted:
                if report is None:
                    self.sitting.failed.add(record_id)
                    continue
                self.sitting.reports[record_id] = report
            elif report is None:
                continue
            # A lost write costs only this game's analysis.
            try:
                self.store.set_analysis(record_id, report.to_json())
            except OSError:
                traceback.print_exc()

    def drain(self) -> None:
        """Run every queued job on this thread (without a worker)."""
        while True:
            try:
                job = self._jobs.get_nowait()
            except queue.Empty:
                return
            self._do(job)

    def close(self) -> None:
        """Stop the worker; the job it is on is abandoned."""
        self._stop.set()
        self._jobs.put(_STOP)

    def _run(self) -> None:
        while not self._stop.is_set():
            self._do(self._jobs.get())

    def _do(self, job: object) -> None:
        if job is _STOP:
            return
        if job is _BACKLOG:
            for record in self._unanalyzed():
                self._analyze(record)
            return
        assert isinstance(job, GameRecord)
        self._analyze(job)

    def _unanalyzed(self) -> list[GameRecord]:
        found = [
            r
            for r in self.store.records()
            if r.full and r.analysis is None and r.id not in self._submitted
        ]
        return found[max(len(found) - self._backlog, 0) :]

    def _analyze(self, record: GameRecord) -> None:
        if self._stop.is_set():
            return
        try:
            report = analyze_record(record, self._solver, self._stop.is_set)
        except Exception:
            traceback.print_exc()
            self._results.put((record.id, None))
            return
        if report is not None:
            self._results.put((record.id, report))
