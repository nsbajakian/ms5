"""Build the standalone app with PyInstaller and zip it for release.

Usage: python packaging/build.py [--check]

Produces packaging/dist/Minesweeper-<version>-<platform>.zip. With
``--check``, the built app is run with ``--self-test`` (no window) and the
build fails if that does not pass.

On macOS, build outside folders synced by iCloud Drive (such as Desktop
and Documents) with ``--dist``: iCloud re-adds Finder attributes that make
the bundle's signature invalid.
"""

from __future__ import annotations

import argparse
import platform
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NAME = "Minesweeper"
DIST = HERE / "dist"
WORK = HERE / "build"


def configure(dist: Path) -> None:
    """Choose the output folder.

    Args:
        dist: Folder for the built app and zip; work files go next to it.
    """
    global DIST, WORK
    DIST = dist.resolve()
    WORK = DIST.parent / f"{DIST.name}-work"


def version() -> str:
    """Read the project version from pyproject.toml.

    Returns:
        Version string.
    """
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def platform_tag() -> str:
    """Name the build platform for the archive.

    Returns:
        For example ``macos-arm64`` or ``windows-x64``.
    """
    machine = (
        platform.machine().lower().replace("amd64", "x64").replace("x86_64", "x64")
    )
    system = {"darwin": "macos", "win32": "windows"}.get(sys.platform, sys.platform)
    return f"{system}-{machine}"


def executable() -> Path:
    """Return the path of the built executable.

    Returns:
        Path inside the .app on macOS, or the .exe on Windows.
    """
    if sys.platform == "darwin":
        return DIST / f"{NAME}.app" / "Contents" / "MacOS" / NAME
    suffix = ".exe" if sys.platform == "win32" else ""
    return DIST / NAME / f"{NAME}{suffix}"


def build() -> None:
    """Run PyInstaller on the spec file."""
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--distpath",
            str(DIST),
            "--workpath",
            str(WORK),
            str(HERE / "minesweeper.spec"),
        ],
        check=True,
        cwd=ROOT,
    )


def sign_macos() -> None:
    """Ad-hoc sign the .app so it runs on Apple Silicon.

    Extended attributes (e.g. quarantine or provenance markers) make
    codesign refuse the bundle, so they are cleared first. This is not a
    Developer ID signature: users still need right-click > Open once.
    """
    app = DIST / f"{NAME}.app"
    subprocess.run(["xattr", "-crs", str(app)], check=True)
    subprocess.run(
        ["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True
    )
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)


def archive() -> Path:
    """Zip the build.

    Returns:
        Path of the zip file.
    """
    target = DIST / f"{NAME}-{version()}-{platform_tag()}.zip"
    target.unlink(missing_ok=True)
    if sys.platform == "darwin":
        # ditto keeps the bundle's symlinks and permissions intact.
        subprocess.run(
            [
                "ditto",
                "-c",
                "-k",
                "--keepParent",
                str(DIST / f"{NAME}.app"),
                str(target),
            ],
            check=True,
        )
    else:
        shutil.make_archive(str(target.with_suffix("")), "zip", DIST, NAME)
    return target


def self_test() -> None:
    """Run the built app's ``--self-test`` twice.

    The first run starts from whatever Numba cache the machine has (none
    on a fresh CI runner, like a user's first launch) and the second
    from the cache the first one wrote, so the output shows what
    compiling the kernels costs at first launch.

    Raises:
        SystemExit: A self-test failed.
    """
    for run in ("first", "second"):
        started = time.perf_counter()
        result = subprocess.run(
            [str(executable()), "--self-test"],
            capture_output=True,
            text=True,
            timeout=300,
        )
        print(f"{run} run: {result.stdout.strip() or '(no output)'}")
        print(f"{run} run took {time.perf_counter() - started:.1f} s")
        if result.returncode != 0:
            print(result.stderr[-4000:], file=sys.stderr)
            raise SystemExit(f"self-test failed with exit code {result.returncode}")


def main() -> int:
    """Build, optionally check, and zip the app.

    Returns:
        Process exit code.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="run the self-test")
    parser.add_argument(
        "--dist", type=Path, help="output folder (default packaging/dist)"
    )
    args = parser.parse_args()
    if args.dist:
        configure(args.dist)
    build()
    if sys.platform == "darwin":
        sign_macos()
    if args.check:
        self_test()
    zipped = archive()
    size = zipped.stat().st_size / 1_000_000
    print(f"Built {zipped} ({size:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
