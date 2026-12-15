"""Run the full CI sequence locally.

Usage: python tools/ci.py [extra pytest arguments]
"""

from __future__ import annotations

import os
import subprocess
import sys

STEPS: tuple[tuple[str, ...], ...] = (
    (sys.executable, "tools/audit_docstrings.py"),
    (sys.executable, "-m", "ruff", "format", "--check", "."),
    (sys.executable, "-m", "ruff", "check", "."),
    (sys.executable, "-m", "mypy", "."),
    # Spread tests over all cores (pytest-xdist).
    (sys.executable, "-m", "pytest", "-n", "auto"),
)

# The Numba kernel, run as plain Python so its coverage can be measured.
JIT_COVERAGE: tuple[str, ...] = (
    sys.executable,
    "-m",
    "pytest",
    "tests/solver/test_fast.py",
    "--cov=solver.fast",
    "--cov-config=tools/coverage-jit.toml",
    "--cov-branch",
    "--cov-report=term-missing",
)


def main(argv: list[str]) -> int:
    """Run every CI step in order, stopping at the first failure.

    Args:
        argv: Extra arguments forwarded to pytest.

    Returns:
        Process exit code.
    """
    for step in (*STEPS, JIT_COVERAGE):
        command = [*step, *argv] if step is STEPS[-1] else list(step)
        env = None
        if step is JIT_COVERAGE:
            env = {**os.environ, "NUMBA_DISABLE_JIT": "1"}
        print(f"\n$ {' '.join(command[1:])}", flush=True)
        result = subprocess.run(command, check=False, env=env)
        if result.returncode != 0:
            print(f"\nCI failed at: {' '.join(command[1:])}")
            return result.returncode
    print("\nCI passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
