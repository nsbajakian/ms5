"""Enforce the package dependency direction from overall_plan.md."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ALLOWED: dict[str, set[str]] = {
    "board": set(),
    "solver": {"board"},
    "proof": {"board", "solver"},
    "analysis": {"board", "solver"},
    "generator": {"board", "solver", "proof", "analysis"},
    "game": {"board", "solver", "proof", "generator", "analysis"},
    "ui": {"board", "solver", "proof", "generator", "analysis", "game"},
    "analytics": {"board", "solver", "proof", "generator", "analysis", "game"},
    "cli": {"board", "solver", "proof", "generator", "analysis", "game"},
}


def _imported_packages(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names & ALLOWED.keys()


def test_dependency_edges() -> None:
    violations: list[str] = []
    for package, allowed in ALLOWED.items():
        for path in (ROOT / package).rglob("*.py"):
            for imported in _imported_packages(path) - allowed - {package}:
                violations.append(f"{path.relative_to(ROOT)} imports {imported}")
    assert violations == []


def test_nothing_imports_analytics() -> None:
    offenders = [
        str(path.relative_to(ROOT))
        for package in ALLOWED.keys() - {"analytics"}
        for path in (ROOT / package).rglob("*.py")
        if "analytics" in _imported_packages(path)
    ]
    assert offenders == []
