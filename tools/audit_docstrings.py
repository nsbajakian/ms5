from __future__ import annotations

import ast
import re
import tomllib
from collections.abc import Iterator
from pathlib import Path

DEFAULT_ROOTS = ("board", "generator", "solver")

GOOGLE_ARGS = re.compile(r"^\s*Args:\s*$", re.MULTILINE)
GOOGLE_RETURNS = re.compile(r"^\s*Returns:\s*$", re.MULTILINE)
GOOGLE_RAISES = re.compile(r"^\s*Raises:\s*$", re.MULTILINE)


def load_config() -> tuple[list[Path], bool, bool]:
    """Load audit configuration from pyproject.toml.

    Returns:
        Configured roots, missing-docstring enforcement flag,
        and Google-style enforcement flag.
    """
    pyproject = Path("pyproject.toml")

    if tomllib is None or not pyproject.exists():
        return ([Path(x) for x in DEFAULT_ROOTS], True, True)

    data = tomllib.loads(pyproject.read_text("utf-8"))

    config = data.get("tool", {}).get("docstring_audit", {})

    roots = [Path(path) for path in config.get("paths", list(DEFAULT_ROOTS))]

    return (
        roots,
        bool(config.get("fail_on_missing", True)),
        bool(config.get("fail_on_invalid_google_style", True)),
    )


ROOTS, FAIL_ON_MISSING, FAIL_ON_STYLE = load_config()


class ReturnAnalyzer(ast.NodeVisitor):
    """Determine whether a callable returns a value."""

    def __init__(self) -> None:
        self.has_return_value = False

    def visit_Return(self, node: ast.Return) -> None:
        if node.value is not None:
            self.has_return_value = True

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        return

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        return

    def visit_Lambda(self, node: ast.Lambda) -> None:
        return


class RaiseAnalyzer(ast.NodeVisitor):
    """Determine whether a callable raises exceptions."""

    def __init__(self) -> None:
        self.has_raise = False

    def visit_Raise(self, node: ast.Raise) -> None:
        self.has_raise = True

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        return

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        return

    def visit_Lambda(self, node: ast.Lambda) -> None:
        return


class AuditVisitor(ast.NodeVisitor):
    """Audit docstring presence and style."""

    def __init__(self, filename: Path) -> None:
        self.filename = filename
        self.failures: list[str] = []
        self.class_stack: list[str] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        qualname = ".".join((*self.class_stack, node.name))

        docstring = ast.get_docstring(node)

        is_exception = any(
            (isinstance(base, ast.Name) and base.id.endswith("Error"))
            or (isinstance(base, ast.Name) and base.id == "Exception")
            or (isinstance(base, ast.Name) and base.id == "RuntimeError")
            for base in node.bases
        )

        if FAIL_ON_MISSING:
            if not docstring:
                label = "exception" if is_exception else "class"

                self.failures.append(
                    f"{self.filename}:{node.lineno}: "
                    f"missing {label} docstring: "
                    f"{qualname}"
                )

        if FAIL_ON_STYLE and docstring:
            summary = docstring.strip().splitlines()[0].strip()

            if not summary:
                self.failures.append(
                    f"{self.filename}:{node.lineno}: empty class docstring: {qualname}"
                )

        self.class_stack.append(node.name)
        self.generic_visit(node)
        self.class_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._check_callable(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._check_callable(node)

    def _check_callable(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        if self._skip(node):
            return

        qualname = ".".join((*self.class_stack, node.name))

        docstring = ast.get_docstring(node)

        if FAIL_ON_MISSING and not docstring:
            self.failures.append(
                f"{self.filename}:{node.lineno}: missing docstring: {qualname}"
            )
            return

        if docstring and FAIL_ON_STYLE:
            self._validate_style(node=node, qualname=qualname, docstring=docstring)

        self.generic_visit(node)

    def _validate_style(
        self,
        *,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        qualname: str,
        docstring: str,
    ) -> None:
        is_constructor = node.name == "__init__"
        is_property = self._is_property(node)

        lines = [line for line in docstring.splitlines() if line.strip()]

        if not lines:
            self.failures.append(
                f"{self.filename}:{node.lineno}: empty docstring: {qualname}"
            )
            return

        args = [arg.arg for arg in node.args.args if arg.arg not in {"self", "cls"}]

        if is_property:
            args = []

        if is_constructor:
            if args and not GOOGLE_ARGS.search(docstring):
                self.failures.append(
                    f"{self.filename}:{node.lineno}: missing Args section: {qualname}"
                )

            if GOOGLE_RETURNS.search(docstring):
                self.failures.append(
                    f"{self.filename}:{node.lineno}: "
                    f"constructor has Returns section: "
                    f"{qualname}"
                )

            return

        if is_property:
            if GOOGLE_ARGS.search(docstring):
                self.failures.append(
                    f"{self.filename}:{node.lineno}: "
                    f"property contains Args section: "
                    f"{qualname}"
                )

        if args and not GOOGLE_ARGS.search(docstring):
            self.failures.append(
                f"{self.filename}:{node.lineno}: missing Args section: {qualname}"
            )

        if self._returns_value(node) and not GOOGLE_RETURNS.search(docstring):
            self.failures.append(
                f"{self.filename}:{node.lineno}: missing Returns section: {qualname}"
            )

        if self._raises_exception(node) and not GOOGLE_RAISES.search(docstring):
            self.failures.append(
                f"{self.filename}:{node.lineno}: missing Raises section: {qualname}"
            )

    def _returns_value(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
        visitor = ReturnAnalyzer()

        for statement in node.body:
            visitor.visit(statement)

        return visitor.has_return_value

    def _raises_exception(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
        visitor = RaiseAnalyzer()

        for statement in node.body:
            visitor.visit(statement)

        return visitor.has_raise

    def _is_property(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
        for dec in node.decorator_list:
            if isinstance(dec, ast.Name) and dec.id == "property":
                return True

            if isinstance(dec, ast.Attribute) and dec.attr in {"setter", "deleter"}:
                return True

        return False

    def _skip(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
        name = node.name

        if name.startswith("_"):
            return name != "__init__"

        return False


def audit_file(path: Path) -> list[str]:
    """Audit a single file.

    Args:
        path: Python source file.

    Returns:
        Audit failures found in the file.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    visitor = AuditVisitor(path)
    visitor.visit(tree)

    return visitor.failures


def iter_python_files() -> Iterator[Path]:
    """Yield source files included in the audit.

    Yields:
        Python files to audit.
    """
    for root in ROOTS:
        if not root.exists():
            continue

        yield from root.rglob("*.py")


def main() -> int:
    """Run the documentation audit.

    Returns:
        Process exit code.
    """
    failures: list[str] = []

    for path in iter_python_files():
        if path.name == "__init__.py":
            continue

        failures.extend(audit_file(path))

    if failures:
        print("\nDocstring audit failed:\n")

        for failure in sorted(failures):
            print(failure)

        print(f"\nTotal violations: {len(failures)}")

        return 1

    print("Docstring audit passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
