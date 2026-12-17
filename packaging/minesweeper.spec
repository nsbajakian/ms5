# PyInstaller spec for the Minesweeper app (one-folder build).
#
# Build with:  python packaging/build.py
#
# Numba's on-disk cache (cache=True in solver/fast.py) needs the module's
# real .py file, so the solver package is shipped as source next to the
# frozen archive. main.py points NUMBA_CACHE_DIR at a per-user folder.

import runpy
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent  # noqa: F821  (SPECPATH is set by PyInstaller)
NAME = "Minesweeper"
VERSION = runpy.run_path(str(ROOT / "game" / "version.py"))["__version__"]

# The version shown in the .exe's Properties dialog. PyInstaller ignores
# it on other platforms.
version_info = None
if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    numbers = (*(int(part) for part in VERSION.split(".")), 0)
    strings = {
        "FileDescription": NAME,
        "FileVersion": VERSION,
        "ProductName": NAME,
        "ProductVersion": VERSION,
    }
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo(
                [StringTable("040904B0", [StringStruct(*i) for i in strings.items()])]
            ),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )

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
    version=version_info,
)
coll = COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False)  # noqa: F821

if sys.platform == "darwin":
    app = BUNDLE(  # noqa: F821
        coll,
        name=f"{NAME}.app",
        bundle_identifier="io.github.nsbajakian.ms5",
        version=VERSION,
        info_plist={"NSHighResolutionCapable": True},
    )
