"""Show every control of the app's style in one window.

A quick way to see the ttk theme, named fonts and widget helpers on a
platform (for example macOS, which CI does not run the UI on) without
playing a game. With ``--shot PATH`` it saves a screenshot instead of
waiting (needs an X11 display and ImageMagick's ``import``), then
exits.

Usage:
    python tools/style_sample.py [--shot PATH]
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui import widgets
from ui.style import install
from ui.theme import FONT_MONO, FONT_TITLE, GAP, Theme

LEVELS = (("Beginner", 1), ("Intermediate", 2), ("Expert", 3))
PARAGRAPH = (
    "Body text wraps at a fixed width. Every window builds its content "
    "from the same helpers, so fonts, colors and spacing match."
)


def build(root: tk.Tk, theme: Theme) -> None:
    """Fill the main window with one of each control.

    Args:
        root: The window.
        theme: Colors.
    """
    root.title("Style sample")
    root.configure(bg=theme.background)
    title = widgets.section(root, theme, first=True)
    widgets.label(title, theme, "Style sample", font=FONT_TITLE).pack(fill="x")
    text = widgets.section(root, theme, "Text")
    widgets.body_text(text, theme, PARAGRAPH)
    widgets.body_text(
        text, theme, "A secondary note in the small font.", secondary=True
    )
    widgets.label(text, theme, "  12   340   5.6 s", font=FONT_MONO).pack(fill="x")
    controls = widgets.section(root, theme, "Controls")
    row = tk.Frame(controls, bg=theme.background)
    row.pack(fill="x", pady=(0, GAP))
    widgets.button(row, "Primary", lambda: None, primary=True).pack(side="left")
    widgets.button(row, "Open...", lambda: None).pack(side="left", padx=(GAP, 0))
    off = widgets.button(row, "Disabled", lambda: None)
    off.state(["disabled"])
    off.pack(side="left", padx=(GAP, 0))
    checks = tk.Frame(controls, bg=theme.background)
    checks.pack(fill="x", pady=(0, GAP))
    for i, name in enumerate(("Probabilities", "Thinking time")):
        variable = tk.BooleanVar(root, value=i == 0)
        widgets.check(checks, name, variable).pack(side="left", padx=(0, GAP * 3))
    choice = tk.IntVar(root, value=1)
    for name, value in (("Wins", 1), ("Times", 2)):
        ttk.Radiobutton(checks, text=name, variable=choice, value=value).pack(
            side="left", padx=(0, GAP * 3)
        )
    fields = tk.Frame(controls, bg=theme.background)
    fields.pack(fill="x", pady=(0, GAP))
    widgets.Choice(fields, LEVELS, 1).widget.pack(side="left")
    ttk.Spinbox(fields, from_=5, to=30, width=4).pack(side="left", padx=(GAP, 0))
    entry = ttk.Entry(fields, width=16)
    entry.insert(0, "Board name")
    entry.pack(side="left", padx=(GAP, 0))
    ttk.Scale(controls, from_=0, to=100, value=30).pack(fill="x", pady=(0, GAP))
    bar = ttk.Progressbar(controls, value=60)
    bar.pack(fill="x")
    panel = widgets.section(root, theme, "Panel")
    holder = tk.Frame(panel, bg=theme.background)
    holder.pack(fill="x")
    text_panel = widgets.text_panel(holder, theme, height=4, width=48)
    widgets.scrolled(text_panel)
    widgets.set_text(
        text_panel, "\n".join(f"Move {n}: opened a cell." for n in range(9))
    )
    widgets.button_row(root, theme, [("Apply", lambda: None)], close=root.destroy)


def main() -> int:
    """Open the sample, or save a screenshot of it.

    Returns:
        Exit status.
    """
    parser = argparse.ArgumentParser(description="Show the app's style.")
    parser.add_argument("--shot", type=Path, help="save a screenshot and exit")
    args = parser.parse_args()
    root = tk.Tk()
    theme = Theme()
    install(root, theme)
    build(root, theme)
    if args.shot is not None:
        root.update()
        root.after(300, root.quit)
        root.mainloop()
        cmd = ["import", "-window", hex(root.winfo_id()), str(args.shot)]
        subprocess.run(cmd, check=True)
        return 0
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
