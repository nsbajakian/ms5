"""Screenshot every window the UI smoke test opens.

Runs the smoke test's steps and, between steps and just before a window
is closed, saves each window it has not captured yet (up to three sizes
per title) as a PNG, then joins them into contact sheets. Used to
compare the look of the UI before and after a style change; it is not
a CI stage and its checks are not the point (the smoke test is).

Needs an X11 display and ImageMagick (``import`` and ``montage``). On a
headless Linux machine:

    xvfb-run -a -s "-screen 0 1920x1200x24" python tools/ui_gallery.py OUT
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tkinter as tk
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import ui_smoke

# Per title, at most this many distinct window sizes are captured.
VARIANTS = 3
SHEET_COLUMNS = 3
SHEET_TILES = 9


class Gallery:
    """Capture windows into a folder, once per title and size."""

    def __init__(self, out: Path) -> None:
        """Start an empty gallery.

        Args:
            out: Folder for the PNG files; created if missing.
        """
        self.out = out
        out.mkdir(parents=True, exist_ok=True)
        self.seen: dict[str, set[tuple[int, int]]] = {}
        self.files: list[Path] = []

    def capture(self, window: tk.Tk | tk.Toplevel) -> None:
        """Save one window if its title and size are new.

        Args:
            window: A ``Tk`` or ``Toplevel`` window.
        """
        try:
            window.update()
            if not window.winfo_ismapped():
                return
            # Raise it: without a compositor, covered parts read as black.
            window.lift()
            window.update()
            title = window.wm_title() or "untitled"
            size = (window.winfo_width(), window.winfo_height())
            sizes = self.seen.setdefault(title, set())
            if size in sizes or len(sizes) >= VARIANTS:
                return
            sizes.add(size)
            stem = "".join(c if c.isalnum() else "_" for c in title)[:40]
            path = self.out / f"{stem}_{len(sizes)}.png"
            subprocess.run(
                ["import", "-window", hex(window.winfo_id()), str(path)],
                check=False,
            )
            if path.exists():
                self.files.append(path)
        except tk.TclError:
            pass  # The window went away while being captured.

    def capture_all(self, root: tk.Tk) -> None:
        """Save the main window and every open top-level window.

        Args:
            root: The main window.
        """
        self.capture(root)
        for child in root.winfo_children():
            if isinstance(child, tk.Toplevel):
                self.capture(child)

    def sheets(self) -> list[Path]:
        """Join the captures into contact sheets of up to nine windows.

        Returns:
            The sheet files written, or none if ``montage`` is missing.
        """
        if shutil.which("montage") is None:
            return []
        written: list[Path] = []
        files = sorted(self.files)
        for start in range(0, len(files), SHEET_TILES):
            sheet = self.out / f"sheet_{start // SHEET_TILES + 1}.png"
            command = [
                "montage",
                *(str(f) for f in files[start : start + SHEET_TILES]),
                "-tile",
                f"{SHEET_COLUMNS}x",
                "-geometry",
                "+8+8",
                "-background",
                "#505050",
                "-title",
                sheet.stem,
                str(sheet),
            ]
            subprocess.run(command, check=False)
            if sheet.exists():
                written.append(sheet)
        return written


def install(gallery: Gallery) -> None:
    """Hook the gallery into the smoke test's step loop and window closing.

    Args:
        gallery: Where captures go.
    """
    step: Callable[[ui_smoke.Smoke], None] = ui_smoke.Smoke.next

    def next_step(self: ui_smoke.Smoke) -> None:
        if not (self.app.session.busy or self.app.autoplay):
            gallery.capture_all(self.app.root)
        step(self)

    destroy = tk.Toplevel.destroy

    def destroy_after_capture(window: tk.Toplevel) -> None:
        gallery.capture(window)
        destroy(window)

    ui_smoke.Smoke.next = next_step  # type: ignore[method-assign]
    tk.Toplevel.destroy = destroy_after_capture  # type: ignore[assignment]


def main() -> int:
    """Run the smoke steps with captures, then write the contact sheets.

    Returns:
        Exit status: 0, or 2 if ImageMagick's ``import`` is missing.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path, help="folder for the screenshots")
    args = parser.parse_args()
    if shutil.which("import") is None:
        print("ImageMagick's import command is needed for captures.")
        return 2
    gallery = Gallery(args.out)
    install(gallery)
    ui_smoke.main()
    sheets = gallery.sheets()
    print(f"\n{len(gallery.files)} windows captured in {args.out}")
    for sheet in sheets:
        print(f"  {sheet}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
