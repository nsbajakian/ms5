"""Launch the Minesweeper application.

With a command-line tool command first (``generate``, ``show``,
``proof``, ``verify``; see ``cli``), it runs that instead of the window.
``--self-test`` generates and verifies an Expert board, once in this
process and once with a worker pool, without opening a window, and exits
non-zero on failure. Release builds run it to check that the frozen app
works and to time its start-up.
"""

from __future__ import annotations

import multiprocessing
import os
import sys
import time
from pathlib import Path
from types import TracebackType

# The command-line tool's commands; the app runs one when given its name.
COMMANDS = ("generate", "show", "proof", "verify", "-h", "--help")


def _user_cache_dir() -> Path:
    """Return the per-user cache folder for this platform."""
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Caches"
    else:
        root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return root / "ms5"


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
    """Generate and verify an Expert board here and on a worker pool.

    A first click before the app's pool is warm generates in this
    process, so both paths are checked, and must give the same board.
    The timings show what start-up costs: loading (or, with an empty
    Numba cache, compiling) the kernels here, then starting the pool.

    Returns:
        Process exit code: 0 when both boards were generated, verified
        and identical.
    """
    from game.version import __version__
    from generator import PRESETS, GenerationRequest, Generator, Level
    from generator.generate import warm_worker
    from proof import ProofChecker

    preset = PRESETS[Level.EXPERT]
    click = (preset.height // 2) * preset.width + preset.width // 2
    request = GenerationRequest(
        preset.width, preset.height, preset.mines, click, preset.difficulty
    )
    started = time.perf_counter()
    warm_worker()
    loaded = time.perf_counter()
    here = Generator().generate(request)
    with Generator(workers=2) as generator:
        pool_started = time.perf_counter()
        generator.start()
        warmed = time.perf_counter()
        pooled = generator.generate(request)
    checker = ProofChecker()
    for result in (here, pooled):
        checker.check(result.board, result.proof, request.policy)
    ok = (
        here.board.mine_count == preset.mines
        and not here.board.is_mine(click)
        and (here.board, here.proof) == (pooled.board, pooled.proof)
    )
    _say(
        f"self-test {'passed' if ok else 'FAILED'} (version {__version__}): "
        f"Expert board with "
        f"{here.proof.step_count} proof steps, "
        f"{'the same' if ok else 'checked'} here and on the pool; "
        f"kernels {loaded - started:.2f} s, pool start "
        f"{warmed - pool_started:.2f} s, generation "
        f"{here.stats.elapsed_ms:.0f} ms here, {pooled.stats.elapsed_ms:.0f} ms "
        f"on the pool; NUMBA_CACHE_DIR="
        f"{os.environ.get('NUMBA_CACHE_DIR', '(default)')}"
    )
    return 0 if ok else 1


def _install_crash_log() -> None:
    """Write errors that end the app to the crash log as well."""
    from game.crashlog import crash_log_path, record_crash
    from game.stats import default_path

    log = crash_log_path(default_path())
    previous = sys.excepthook

    def hook(
        kind: type[BaseException], error: BaseException, tb: TracebackType | None
    ) -> None:
        record_crash(log, kind, error, tb)
        if sys.stderr is not None:
            previous(kind, error, tb)

    sys.excepthook = hook


def main() -> int:
    """Run the app, or the self-test with ``--self-test``.

    Returns:
        Process exit code.
    """
    multiprocessing.freeze_support()
    _configure_frozen()
    if "--self-test" in sys.argv[1:]:
        return self_test()
    if sys.argv[1:2] and sys.argv[1] in COMMANDS:
        from cli import main as command

        return command(sys.argv[1:])
    _install_crash_log()
    from ui import run

    run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
