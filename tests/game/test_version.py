from __future__ import annotations

from pathlib import Path

from game.version import __version__


def test_the_changelog_describes_the_current_version() -> None:
    changelog = Path(__file__).resolve().parents[2] / "CHANGELOG.md"
    assert f"\n## {__version__} " in changelog.read_text(encoding="utf-8")
