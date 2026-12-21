"""Mutation testing for the core logic.

Usage:
    python tools/mutation.py [--jobs N] [--out results.json] [module ...]

Each mutant changes one operator, constant or statement in a target
module. The tool copies the repository into scratch directories (the
working tree is never modified), applies one mutant at a time and runs
the module's test subset with ``-x``. A mutant is *killed* when a test
fails, *survived* when all pass, and *timeout* when the run takes far
longer than the unmutated baseline. Survivors are re-run against the
whole test suite before being reported.

With ``--baseline FILE`` the run fails when a module has more
survivors than the file allows (its known equivalent mutants, listed in
docs/mutation.md), or when a module in the run is missing from it. A
weekly workflow (.github/workflows/mutation.yml) runs it that way.
``--write-baseline FILE`` records the run's survivor counts instead.

Not part of the pull request checks: a full run executes several
hundred test runs (about 15 minutes on 8 cores).
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Module -> tests that exercise it (run with -x for fast kills).
TARGETS: dict[str, tuple[str, ...]] = {
    "solver/constraint.py": ("tests/solver", "tests/proof"),
    "solver/rules.py": ("tests/solver", "tests/proof"),
    "solver/enumeration.py": ("tests/solver", "tests/proof"),
    "solver/probability.py": ("tests/solver", "tests/analysis"),
    "proof/checker.py": ("tests/proof", "tests/solver/test_enumeration.py"),
    "game/replay.py": ("tests/game",),
    "game/stats.py": ("tests/game",),
    "game/save.py": ("tests/game",),
    "generator/difficulty.py": ("tests/generator", "tests/game/test_levels.py"),
}

COMPARE_SWAPS: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
}
BINOP_SWAPS: dict[type[ast.operator], type[ast.operator]] = {
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
    ast.Mult: ast.Add,
    ast.FloorDiv: ast.Mult,
    ast.Div: ast.Mult,
    ast.Mod: ast.FloorDiv,
    ast.BitOr: ast.BitAnd,
    ast.BitAnd: ast.BitOr,
}


@dataclass(frozen=True)
class Mutant:
    """One single-point change to a module."""

    module: str
    index: int
    line: int
    description: str


@dataclass
class Outcome:
    """Result of running the tests against one mutant."""

    module: str
    index: int
    line: int
    description: str
    status: str
    seconds: float


class _Sites(ast.NodeTransformer):
    """Walk a module in a fixed order, numbering mutation sites.

    With ``apply`` set, the site with that number is mutated; otherwise
    sites are only recorded.
    """

    def __init__(self, apply: int | None = None) -> None:
        self.apply = apply
        self.count = 0
        self.found: list[tuple[int, str]] = []

    def _site(self, node: ast.AST, description: str) -> bool:
        index = self.count
        self.count += 1
        self.found.append((getattr(node, "lineno", 0), description))
        return index == self.apply

    # Never mutate docstrings, annotations, imports or type-only blocks.
    def visit_Import(self, node: ast.Import) -> ast.AST:
        return node

    def visit_ImportFrom(self, node: ast.ImportFrom) -> ast.AST:
        return node

    def visit_AnnAssign(self, node: ast.AnnAssign) -> ast.AST:
        if node.value is not None:
            node.value = self.visit(node.value)
        return node

    def visit_arg(self, node: ast.arg) -> ast.AST:
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        # Body and default values only: decorators and the return
        # annotation are left alone (docstrings are skipped by visit_Expr).
        node.args = self.visit(node.args)
        node.body = [self.visit(statement) for statement in node.body]
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
        node.body = [self.visit(s) for s in node.body]
        return node

    def visit_If(self, node: ast.If) -> ast.AST:
        test = node.test
        if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
            return node
        return self.generic_visit(node)

    def visit_Expr(self, node: ast.Expr) -> ast.AST:
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return node
        return self.generic_visit(node)

    def visit_Compare(self, node: ast.Compare) -> ast.AST:
        self.generic_visit(node)
        for position, op in enumerate(node.ops):
            swap = COMPARE_SWAPS.get(type(op))
            if swap is not None and self._site(
                node, f"{type(op).__name__} -> {swap.__name__}"
            ):
                node.ops[position] = swap()
        return node

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        self.generic_visit(node)
        swap = BINOP_SWAPS.get(type(node.op))
        if swap is not None and self._site(
            node, f"{type(node.op).__name__} -> {swap.__name__}"
        ):
            node.op = swap()
        return node

    def visit_AugAssign(self, node: ast.AugAssign) -> ast.AST:
        self.generic_visit(node)
        swap = BINOP_SWAPS.get(type(node.op))
        if swap is not None and self._site(
            node, f"augmented {type(node.op).__name__} -> {swap.__name__}"
        ):
            node.op = swap()
        return node

    def visit_BoolOp(self, node: ast.BoolOp) -> ast.AST:
        self.generic_visit(node)
        swap: ast.boolop = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        if self._site(node, f"{type(node.op).__name__} -> {type(swap).__name__}"):
            node.op = swap
        return node

    def visit_UnaryOp(self, node: ast.UnaryOp) -> ast.AST:
        self.generic_visit(node)
        if isinstance(node.op, (ast.Not, ast.USub)) and self._site(
            node, f"remove {type(node.op).__name__}"
        ):
            return node.operand
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        value = node.value
        if isinstance(value, bool):
            if self._site(node, f"{value} -> {not value}"):
                return ast.copy_location(ast.Constant(not value), node)
        elif isinstance(value, int) and self._site(node, f"{value} -> {value + 1}"):
            return ast.copy_location(ast.Constant(value + 1), node)
        return node

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        func = node.func
        if isinstance(func, ast.Name) and func.id in ("max", "min"):
            other = "min" if func.id == "max" else "max"
            if self._site(node, f"{func.id}() -> {other}()"):
                node.func = ast.copy_location(ast.Name(other, ast.Load()), func)
        return node

    def visit_Raise(self, node: ast.Raise) -> ast.AST:
        if self._site(node, "raise -> pass"):
            return ast.copy_location(ast.Pass(), node)
        return node

    def visit_Continue(self, node: ast.Continue) -> ast.AST:
        if self._site(node, "continue -> pass"):
            return ast.copy_location(ast.Pass(), node)
        return node

    def visit_Break(self, node: ast.Break) -> ast.AST:
        if self._site(node, "break -> pass"):
            return ast.copy_location(ast.Pass(), node)
        return node


def mutants(module: str) -> list[Mutant]:
    """List every mutant of a module.

    Args:
        module: Path relative to the repository root.

    Returns:
        Mutants in a fixed order.
    """
    tree = ast.parse((ROOT / module).read_text(encoding="utf-8"))
    sites = _Sites()
    sites.visit(tree)
    return [
        Mutant(module, index, line, description)
        for index, (line, description) in enumerate(sites.found)
    ]


def mutated_source(module: str, index: int) -> str:
    """Return a module's source with one mutant applied.

    Args:
        module: Path relative to the repository root.
        index: Mutant number from ``mutants``.

    Returns:
        Unparsed source.
    """
    tree = ast.parse((ROOT / module).read_text(encoding="utf-8"))
    tree = _Sites(apply=index).visit(tree)
    ast.fix_missing_locations(tree)
    return ast.unparse(tree)


def _copy_repo(destination: Path) -> None:
    files = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    for name in files:
        source = ROOT / name
        if source.is_file():
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)


def _pytest(workdir: Path, tests: tuple[str, ...], timeout: float) -> str:
    env = {**os.environ, "HYPOTHESIS_PROFILE": "ci", "PYTHONDONTWRITEBYTECODE": "1"}
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-x",
        "-q",
        "-p",
        "no:cacheprovider",
        "--no-cov",
        "-n",
        "0",
        *tests,
    ]
    try:
        result = subprocess.run(
            command,
            cwd=workdir,
            env=env,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return "timeout"
    return "survived" if result.returncode == 0 else "killed"


def _worker_dirs(base: Path, jobs: int) -> Iterator[Path]:
    for number in range(jobs):
        workdir = base / f"copy{number}"
        _copy_repo(workdir)
        yield workdir


def run(modules: list[str], jobs: int) -> list[Outcome]:
    """Run every mutant of the given modules.

    Args:
        modules: Target modules.
        jobs: Parallel scratch copies.

    Returns:
        One outcome per mutant; survivors are confirmed with the full
        test suite.
    """
    base = Path(tempfile.mkdtemp(prefix="mutation-"))
    workdirs = list(_worker_dirs(base, jobs))
    free: list[Path] = list(workdirs)

    baselines: dict[str, float] = {}
    for module in modules:
        started = time.perf_counter()
        status = _pytest(workdirs[0], TARGETS[module], timeout=600)
        if status != "survived":
            raise SystemExit(f"Unmutated tests fail for {module}: {status}")
        baselines[module] = time.perf_counter() - started

    todo = [m for module in modules for m in mutants(module)]
    print(f"{len(todo)} mutants across {len(modules)} modules", flush=True)

    lock = threading.Lock()

    def attempt(mutant: Mutant) -> Outcome:
        with lock:
            workdir = free.pop()
        try:
            target = workdir / mutant.module
            original = target.read_text(encoding="utf-8")
            target.write_text(
                mutated_source(mutant.module, mutant.index), encoding="utf-8"
            )
            started = time.perf_counter()
            timeout = max(30.0, baselines[mutant.module] * 4)
            status = _pytest(workdir, TARGETS[mutant.module], timeout)
            if status == "survived":
                status = _pytest(workdir, ("tests",), timeout * 4)
            target.write_text(original, encoding="utf-8")
            return Outcome(
                **asdict(mutant),
                status=status,
                seconds=round(time.perf_counter() - started, 2),
            )
        finally:
            with lock:
                free.append(workdir)

    outcomes: list[Outcome] = []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for done, outcome in enumerate(pool.map(attempt, todo), start=1):
            outcomes.append(outcome)
            if outcome.status != "killed":
                print(
                    f"[{done}/{len(todo)}] {outcome.status.upper()} "
                    f"{outcome.module}:{outcome.line} {outcome.description}",
                    flush=True,
                )
    shutil.rmtree(base, ignore_errors=True)
    return outcomes


def summary(outcomes: list[Outcome]) -> str:
    """Render a per-module results table.

    Args:
        outcomes: Mutant outcomes.

    Returns:
        Markdown table.
    """
    lines = [
        "| Module | Mutants | Killed | Survived | Timeout | Score |",
        "|---|---|---|---|---|---|",
    ]
    for module in dict.fromkeys(o.module for o in outcomes):
        rows = [o for o in outcomes if o.module == module]
        killed = sum(o.status in ("killed", "timeout") for o in rows)
        survived = sum(o.status == "survived" for o in rows)
        timeout = sum(o.status == "timeout" for o in rows)
        lines.append(
            f"| {module} | {len(rows)} | {killed - timeout} | {survived} "
            f"| {timeout} | {100 * killed / len(rows):.1f}% |"
        )
    return "\n".join(lines)


def check_baseline(outcomes: list[Outcome], allowed: dict[str, int]) -> list[str]:
    """Compare survivor counts with the baseline.

    Args:
        outcomes: Mutant outcomes.
        allowed: Survivors each module may have.

    Returns:
        One line per module over its allowance (with its survivors), or
        missing from the baseline; empty when the run passes.
    """
    problems: list[str] = []
    for module in dict.fromkeys(o.module for o in outcomes):
        survivors = [
            o for o in outcomes if o.module == module and o.status == "survived"
        ]
        if module not in allowed:
            problems.append(f"{module} is not in the baseline")
        elif len(survivors) > allowed[module]:
            listed = "; ".join(f"line {o.line}: {o.description}" for o in survivors)
            problems.append(
                f"{module}: {len(survivors)} survivors, {allowed[module]} allowed "
                f"({listed})"
            )
    return problems


def survivor_counts(outcomes: list[Outcome]) -> dict[str, int]:
    """Count survivors per module, as a baseline.

    Args:
        outcomes: Mutant outcomes.

    Returns:
        Survivors per module, in run order.
    """
    return {
        module: sum(o.module == module and o.status == "survived" for o in outcomes)
        for module in dict.fromkeys(o.module for o in outcomes)
    }


def main() -> int:
    """Run mutation testing from the command line.

    Returns:
        Process exit code.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modules", nargs="*", default=list(TARGETS))
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--baseline", type=Path, help="fail above these survivors")
    parser.add_argument("--write-baseline", type=Path, help="record survivor counts")
    args = parser.parse_args()
    outcomes = run(args.modules, args.jobs)
    if args.out:
        args.out.write_text(
            json.dumps([asdict(o) for o in outcomes], indent=1), encoding="utf-8"
        )
    print(summary(outcomes))
    if args.write_baseline:
        args.write_baseline.write_text(
            json.dumps(survivor_counts(outcomes), indent=1) + "\n", encoding="utf-8"
        )
    if args.baseline:
        allowed = json.loads(args.baseline.read_text(encoding="utf-8"))
        problems = check_baseline(outcomes, allowed)
        for problem in problems:
            print(f"BASELINE: {problem}")
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
