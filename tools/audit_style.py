"""Report styling written outside the shared theme.

Every window takes its colors from ``ui.theme.Theme``, its fonts from
the named fonts, its paddings from the spacing constants and its
controls from ttk (see ``docs/style_plan.md``). This audit reads the
``ui`` package and reports, per line:

- a color literal such as ``"#1A1D22"``;
- a font tuple such as ``("TkDefaultFont", 12)``;
- a classic Tk control that has a ttk replacement (``tk.Button``,
  ``tk.Checkbutton``, ``tk.Radiobutton``, ``tk.OptionMenu``,
  ``tk.Scale``, ``tk.Scrollbar``, ``tk.Spinbox``, ``tk.Entry``);
- a padding given as a number other than 0, rather than ``GAP``,
  ``PAD`` or ``SECTION``.

The files that define the style are exempt. It only reads source, so
it needs nothing but the standard library.

Usage:
    python tools/audit_style.py [--strict]

Without ``--strict`` it always exits 0 (report only); with it, it exits
1 when anything is reported. The CI ``lint`` stage runs it with
``--strict``.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parent.parent
PACKAGE: Final = ROOT / "ui"
# The files that define the style. ``scaling.py`` sizes the board's fonts
# with the cell; ``darkmode.py`` holds no styling.
EXEMPT: Final = frozenset({"theme.py", "style.py", "widgets.py", "scaling.py"})
COLOR: Final = re.compile(r"#(?:[0-9A-Fa-f]{3}){1,2}")
FONT_BASES: Final = frozenset(
    {
        "TkDefaultFont",
        "TkTextFont",
        "TkFixedFont",
        "TkHeadingFont",
        "TkCaptionFont",
        "TkSmallCaptionFont",
        "TkMenuFont",
        "TkTooltipFont",
        "TkIconFont",
        "Courier",
        "Helvetica",
        "Times",
        "Arial",
        "Consolas",
        "Menlo",
        "Segoe UI",
    }
)
CLASSIC: Final = frozenset(
    {
        "Button",
        "Checkbutton",
        "Radiobutton",
        "OptionMenu",
        "Scale",
        "Scrollbar",
        "Spinbox",
        "Entry",
    }
)
PADDING: Final = frozenset({"padx", "pady", "ipadx", "ipady", "padding"})


@dataclass(frozen=True, slots=True, order=True)
class Finding:
    """One piece of styling written outside the theme."""

    path: Path
    line: int
    message: str

    def __str__(self) -> str:
        """Return the finding as ``path:line: message``.

        Returns:
            The formatted finding.
        """
        return f"{self.path.relative_to(ROOT).as_posix()}:{self.line}: {self.message}"


def _numbers(node: ast.expr) -> list[int | float]:
    """Return the nonzero number literals a padding value is made of.

    Args:
        node: The padding value: a number, or a tuple of them.

    Returns:
        Its nonzero literal numbers; names and other expressions count
        as fine.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return [node.value] if node.value != 0 else []
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return _numbers(node.operand)
    if isinstance(node, ast.Tuple):
        return [n for element in node.elts for n in _numbers(element)]
    return []


def audit_source(path: Path, source: str) -> Iterator[Finding]:
    """Find styling written outside the theme in one module.

    Args:
        path: The module's path, for the report.
        source: Its text.

    Yields:
        Each finding, in no particular order.
    """
    tree = ast.parse(source, filename=str(path))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and COLOR.fullmatch(node.value)
        ):
            yield Finding(path, node.lineno, f"color literal {node.value!r}")
        elif isinstance(node, ast.Tuple) and node.elts:
            first = node.elts[0]
            if isinstance(first, ast.Constant) and first.value in FONT_BASES:
                yield Finding(path, node.lineno, f"font tuple ({first.value!r}, ...)")
        elif isinstance(node, ast.Call):
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr in CLASSIC
                and isinstance(func.value, ast.Name)
                and func.value.id == "tk"
            ):
                yield Finding(path, node.lineno, f"tk.{func.attr}: use ttk")
            for keyword in node.keywords:
                if keyword.arg in PADDING and _numbers(keyword.value):
                    yield Finding(
                        path,
                        node.lineno,
                        f"{keyword.arg}={ast.unparse(keyword.value)}: use GAP, "
                        "PAD or SECTION",
                    )


def audit(package: Path = PACKAGE) -> list[Finding]:
    """Audit every module of a package except the exempt ones.

    Args:
        package: The package folder.

    Returns:
        All findings, sorted by file and line.
    """
    findings: list[Finding] = []
    for path in sorted(package.rglob("*.py")):
        if path.name in EXEMPT:
            continue
        findings.extend(audit_source(path, path.read_text("utf-8")))
    return sorted(findings)


def main(argv: list[str] | None = None) -> int:
    """Print the findings and a count per file.

    Args:
        argv: Command-line arguments; ``sys.argv`` when None.

    Returns:
        Exit status: 1 with ``--strict`` and findings, else 0.
    """
    parser = argparse.ArgumentParser(description="Report styling outside the theme.")
    parser.add_argument(
        "--strict", action="store_true", help="exit 1 when anything is reported"
    )
    parser.add_argument(
        "--quiet", action="store_true", help="print only the count per file"
    )
    args = parser.parse_args(argv)
    findings = audit()
    if not args.quiet:
        for finding in findings:
            print(finding)
    per_file: dict[Path, int] = {}
    for finding in findings:
        per_file[finding.path] = per_file.get(finding.path, 0) + 1
    for path, count in per_file.items():
        print(f"{count:4d}  {path.relative_to(ROOT).as_posix()}")
    print(f"Style audit: {len(findings)} finding(s) in {len(per_file)} file(s).")
    return 1 if args.strict and findings else 0


if __name__ == "__main__":
    sys.exit(main())
