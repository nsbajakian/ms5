"""Run the CI checks: the single definition of every CI step.

Usage:
    python tools/ci.py [STAGE ...] [PYTEST_ARG ...]

Stages (default ``all``):
    lint    docstring audit, style audit (report only), ruff format --check,
            ruff check
    types   mypy --strict
    tests   pytest on all cores with 100% coverage
    kernel  Numba kernel tests with the JIT disabled, 100% coverage
    warm    compile the Numba kernels into the cache (used by CI)
    smoke   scripted smoke test of the real Tk app (opens a window)
    all     lint, types, tests, kernel, in that order

Arguments that are not stage names are passed to pytest in the ``tests``
stage. The GitHub Actions workflow calls these stages, so local runs and
CI run the same commands.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


@dataclass(frozen=True)
class Step:
    """One command of a stage."""

    label: str
    command: tuple[str, ...]
    env: Mapping[str, str] = field(default_factory=dict)


def ruff_command() -> tuple[str, ...]:
    """Return how to run ruff.

    Uses the installed ruff when the project is installed; otherwise (the
    lightweight CI lint job) runs the version pinned in pyproject.toml
    through ``uvx``.

    Returns:
        Command prefix for ruff.
    """
    if importlib.util.find_spec("ruff") is not None:
        return (PY, "-m", "ruff")
    if shutil.which("uvx") is None:
        raise SystemExit("ruff is not installed and uvx is not available")
    data = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    dev = data["project"]["optional-dependencies"]["dev"]
    pinned = next(d for d in dev if d.startswith("ruff"))
    return ("uvx", pinned.replace("==", "@"))


def lint_steps() -> list[Step]:
    """Build the lint stage.

    Returns:
        Docstring audit, style audit and ruff steps.
    """
    ruff = ruff_command()
    check = [*ruff, "check", "."]
    if os.environ.get("GITHUB_ACTIONS") == "true":
        check.append("--output-format=github")
    return [
        Step("docstring audit", (PY, "tools/audit_docstrings.py")),
        # Report only until every window is on the shared style
        # (docs/style_plan.md, Phase 5 turns on --strict).
        Step("style audit", (PY, "tools/audit_style.py", "--quiet")),
        Step("ruff format", (*ruff, "format", "--check", ".")),
        Step("ruff check", tuple(check)),
    ]


def stage_steps(stage: str, pytest_args: Sequence[str]) -> list[Step]:
    """Build the steps of one stage.

    Args:
        stage: Stage name.
        pytest_args: Extra arguments for the tests stage.

    Returns:
        Steps to run.
    """
    if stage == "lint":
        return lint_steps()
    if stage == "types":
        return [Step("mypy", (PY, "-m", "mypy", "."))]
    if stage == "tests":
        # Work stealing keeps all cores busy when a few tests run long.
        command = (PY, "-m", "pytest", "-n", "auto", "--dist", "worksteal")
        return [Step("pytest", (*command, *pytest_args))]
    if stage == "kernel":
        # The Numba kernel, run as plain Python so its coverage is measured.
        return [
            Step(
                "kernel coverage",
                (
                    PY,
                    "-m",
                    "pytest",
                    "tests/solver/test_fast.py",
                    "--cov=solver.fast",
                    "--cov-config=tools/coverage-jit.toml",
                    "--cov-branch",
                    "--cov-report=term-missing",
                ),
                {"NUMBA_DISABLE_JIT": "1"},
            )
        ]
    if stage == "warm":
        code = "from generator.generate import warm_worker; warm_worker()"
        return [Step("warm Numba cache", (PY, "-c", code))]
    if stage == "smoke":
        return [Step("UI smoke test", (PY, "tools/ui_smoke.py"))]
    raise ValueError(f"unknown stage {stage!r}")


STAGES = ("lint", "types", "tests", "kernel", "warm", "smoke")
ALL = ("lint", "types", "tests", "kernel")


def parse(argv: Sequence[str]) -> tuple[list[str], list[str]]:
    """Split arguments into stages and pytest arguments.

    Args:
        argv: Command-line arguments.

    Returns:
        ``(stages, pytest_args)``; ``all`` (or no stage) expands to the
        full sequence.
    """
    stages: list[str] = []
    rest: list[str] = []
    for arg in argv:
        if arg == "all":
            stages.extend(ALL)
        elif arg in STAGES:
            stages.append(arg)
        else:
            rest.append(arg)
    return (stages or list(ALL)), rest


def main(argv: Sequence[str]) -> int:
    """Run the requested stages in order, stopping at the first failure.

    Args:
        argv: Stage names and extra pytest arguments.

    Returns:
        Process exit code.
    """
    stages, pytest_args = parse(argv)
    for stage in stages:
        for step in stage_steps(stage, pytest_args):
            print(f"\n[{stage}] $ {' '.join(step.command)}", flush=True)
            env = {**os.environ, **step.env}
            result = subprocess.run(step.command, check=False, env=env, cwd=ROOT)
            if result.returncode != 0:
                print(f"\nCI failed at {stage}: {step.label}")
                return result.returncode
    print(f"\nCI passed ({', '.join(stages)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
