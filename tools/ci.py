"""Run the full CI sequence locally.

Usage: python tools/ci.py [extra pytest arguments]
"""

from __future__ import annotations

import subprocess
import sys

STEPS: tuple[tuple[str, ...], ...] = (
    (sys.executable, "tools/audit_docstrings.py"),
    (sys.executable, "-m", "ruff", "format", "--check", "."),
    (sys.executable, "-m", "ruff", "check", "."),
    (sys.executable, "-m", "mypy", "."),
    (sys.executable, "-m", "pytest", "-n", "auto", "--dist", "worksteal"),
)


def main(argv: list[str]) -> int:
    """Run every CI step in order, stopping at the first failure.

    Args:
        argv: Extra arguments forwarded to pytest.

    Returns:
        Process exit code.
    """
    for step in STEPS:
        command = [*step, *argv] if "pytest" in step else list(step)
        print(f"\n$ {' '.join(command[1:])}", flush=True)
        result = subprocess.run(command, check=False)
        if result.returncode != 0:
            print(f"\nCI failed at: {' '.join(command[1:])}")
            return result.returncode
    print("\nCI passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
