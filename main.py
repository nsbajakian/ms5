"""Launch the Minesweeper application.

``--self-test`` generates and verifies an Expert board with a worker pool,
without opening a window, and exits non-zero on failure. Release builds
run it to check that the frozen app works.
"""

from __future__ import annotations

import multiprocessing
import os
import sys
import time
from pathlib import Path


def _user_cache_dir() -> Path:
    """Return the per-user cache folder for this platform."""
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Caches"
    else:
        root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return root / "minesweeper4"


def _configure_frozen() -> None:
    """Prepare a PyInstaller build before Numba is imported.

    A frozen app cannot write Numba's compile cache next to its modules,
    so the cache goes to a per-user folder. Worker processes inherit the
    setting through the environment.
    """
    if getattr(sys, "frozen", False) and "NUMBA_CACHE_DIR" not in os.environ:
        cache = _user_cache_dir() / "numba"
        cache.mkdir(parents=True, exist_ok=True)
        os.environ["NUMBA_CACHE_DIR"] = str(cache)


def _say(text: str) -> None:
    # Windowed Windows builds have no console: sys.stdout is None there.
    if sys.stdout is not None:
        print(text, flush=True)


def self_test() -> int:
    """Generate and verify an Expert board without a window.

    Returns:
        Process exit code: 0 when the board was generated and verified.
    """
    from generator import PRESETS, GenerationRequest, Generator, Level
    from proof import ProofChecker

    preset = PRESETS[Level.EXPERT]
    click = (preset.height // 2) * preset.width + preset.width // 2
    started = time.perf_counter()
    with Generator(workers=2) as generator:
        generator.start()
        warmed = time.perf_counter()
        result = generator.generate(
            GenerationRequest(
                preset.width, preset.height, preset.mines, click, preset.difficulty
            )
        )
    ProofChecker().check(result.board, result.proof, result.request.policy)
    ok = result.board.mine_count == preset.mines and not result.board.is_mine(click)
    _say(
        f"self-test {'passed' if ok else 'FAILED'}: Expert board with "
        f"{result.proof.step_count} proof steps; pool start "
        f"{warmed - started:.2f} s, generation {result.stats.elapsed_ms:.0f} ms; "
        f"NUMBA_CACHE_DIR={os.environ.get('NUMBA_CACHE_DIR', '(default)')}"
    )
    return 0 if ok else 1


def main() -> int:
    """Run the app, or the self-test with ``--self-test``.

    Returns:
        Process exit code.
    """
    multiprocessing.freeze_support()
    _configure_frozen()
    if "--self-test" in sys.argv[1:]:
        return self_test()
    from ui import run

    run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
