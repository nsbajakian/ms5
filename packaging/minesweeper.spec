# PyInstaller spec for the Minesweeper app (one-folder build).
#
# Build with:  python packaging/build.py
#
# Numba's on-disk cache (cache=True in solver/fast.py) needs the module's
# real .py file, so the solver package is shipped as source next to the
# frozen archive. main.py points NUMBA_CACHE_DIR at a per-user folder.

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent  # noqa: F821  (SPECPATH is set by PyInstaller)
NAME = "Minesweeper"

a = Analysis(  # noqa: F821
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    hiddenimports=collect_submodules("numba") + collect_submodules("llvmlite"),
    excludes=["hypothesis", "pytest", "mypy", "ruff", "analytics", "tests"],
    module_collection_mode={"solver": "py"},
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=NAME,
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False)  # noqa: F821

if sys.platform == "darwin":
    app = BUNDLE(  # noqa: F821
        coll,
        name=f"{NAME}.app",
        bundle_identifier="io.github.nsbajakian.minesweeper4",
        info_plist={"NSHighResolutionCapable": True},
    )
