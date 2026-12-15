"""Benchmark generation and write a Markdown report.

Usage: python tools/benchmark.py [--seeds N] [--levels a,b] [--out PATH]
"""

from __future__ import annotations

import argparse
import platform
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analytics import render_markdown, run_level
from generator import Level


def main() -> int:
    """Run the benchmark.

    Returns:
        Process exit code.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=100)
    parser.add_argument("--levels", default=",".join(level.value for level in Level))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    reports = []
    for name in args.levels.split(","):
        report = run_level(Level(name), range(args.seeds))
        print(
            f"{name}: p50 {report.p50_ms:.0f} ms, p95 {report.p95_ms:.0f} ms",
            flush=True,
        )
        reports.append(report)
    header = (
        f"# Generation benchmark\n\n{args.seeds} seeds per level, first click in "
        f"the centre. Python {platform.python_version()} on {platform.machine()}.\n\n"
    )
    text = header + render_markdown(reports)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
