# Plan: one visual style for the whole UI

Every window styles its own widgets today, so the app looks like
several apps. This plan moves all styling into one place and then
moves each window onto it. Generation, proofs and saves do not change,
so the golden tests stay as they are.

## What is wrong now (survey, 2026-12-21)
Found by reading `ui/` and screenshotting every window from the smoke
test under Xvfb.

- **Buttons.** Every window uses plain `tk.Button` with Tk's default
  light gray face, so bright gray slabs sit on the dark windows
  (Preferences key buttons, This week, Probability training, Proof).
  Disabled buttons are light gray too. On macOS `tk.Button` ignores
  colors entirely. Only the Windows menu bar (`DarkMenuBar`) has dark
  buttons, with its own private `_Palette`.
- **Other controls.** `tk.Checkbutton` draws a box outline around each
  label (Preferences, Replay). `tk.OptionMenu`, `tk.Spinbox`,
  `tk.Entry`, `tk.Scale` and `tk.Scrollbar` keep their native light
  look (Editor, Charts, Ratings, Probability training, Proof graph).
  Option menus show raw values ("beginner") where the rest of the UI
  says "Beginner".
- **Fonts.** About 25 hand-written font tuples at sizes 10, 11, 12 and
  14, bold or not, and many widgets with no font at all, which falls
  back to each widget class's default. `tk.Text` panels (the main
  explanation panel, Replay) default to the fixed-width font, so
  monospaced and proportional text sit side by side.
- **Spacing.** Paddings of 1, 2, 4, 6, 8, 10 and 12 pixels, chosen per
  window; Preferences and This sitting use 12, the rest mostly 8.
  Section headings in Preferences are smaller than the body text.
- **Colors.** `ui/theme.py` holds a muted `Theme` plus loose module
  constants in a much brighter set (`#6CA6FF`, `#6FCF7F`, `#FF5C5C`,
  `#FFB347`), and ten color literals live outside it (`proof_graph.py`,
  `replay_window.py`, `board_view.py`, `puzzle_window.py`).
  `risk_color` yields neon green (`#50FF60`) beside the muted numbers.
- **Windows and buttons rows.** Each window sets its own title, title
  bar, background and resizing. Close buttons are bottom right
  (Preferences), centered (Why not?) or missing; Escape closes some
  windows and not others. Native `tk.Menu` (Linux, macOS) and message
  boxes are left in the system's light colors.

## Decided (confirmed by the user, 2026-12-21)
1. **ttk with one custom theme** for controls: buttons, check and
   radio buttons, entries, spin boxes, combo boxes (in place of
   `tk.OptionMenu`), scales, scroll bars and progress bars. The theme
   is built on `clam`, which honors colors on Windows, macOS and Linux,
   so buttons are dark everywhere, and the custom Windows menu bar can
   use the same button style. `tk.Canvas`, `tk.Text`, `tk.Listbox`
   and plain frames and labels stay `tk`, colored from the theme.
2. **Design tokens in `ui/theme.py`**, nothing styled anywhere else:
   - Surfaces: window, panel, raised (button), hover, pressed, border.
   - Text: primary, secondary (captions, axes), disabled.
   - Accents, one muted set used by every feature: accent (blue),
     success (green), caution (amber), danger (red), plus the
     highlight set. The bright highlight and chart colors are toned
     down to match the rest of the palette. Board highlights, replay verdicts, chart series,
     the proof graph tiers and the heatmap all draw from it.
   - Fonts: named Tk fonts `ms5.body`, `ms5.small`, `ms5.heading`,
     `ms5.title`, `ms5.mono` (only for aligned numbers), created once
     at startup and scaled with the DPI factor. Board fonts keep
     following the cell size (`scaling.py`).
   - Spacing: `GAP` 4, `PAD` 8, `SECTION` 16; nothing else.
3. **Widget helpers in a new `ui/widgets.py`**: `window(parent,
   title)` (background, dark title bar, transient, Escape closes), `section(parent, heading)`, `body_text`,
   `button_row(parent, primary, *others)` with Close always last and
   right-aligned, `text_panel` (proportional font, theme colors,
   read-only), `scrolled(widget)`. Windows call these and pass no
   colors or fonts.
4. **Proportional text everywhere**, including the explanation and
   replay panels; columns of numbers (statistics, ratings, proof list)
   use `ms5.mono` or tab stops so they still line up.
5. **Native parts that cannot be themed stay native**: message boxes
   and file dialogs. Native menus get the theme's colors where the
   platform allows it (Linux); macOS keeps the system menu bar.
6. **A style audit**, `tools/audit_style.py`, in the `lint` stage: no
   color literal, font tuple or `tk.Button`/`tk.Checkbutton`/
   `tk.OptionMenu`/`tk.Scale`/`tk.Scrollbar`/`tk.Spinbox`/`tk.Entry`
   outside `theme.py` and `widgets.py`, and only the spacing constants
   as padding. Report-only until Phase 5, failing after.
7. **A screenshot gallery**, `tools/ui_gallery.py`: runs the smoke
   steps under a display, captures each window once, and writes PNGs
   and a contact sheet to a folder given on the command line. Used for
   before/after review in every phase; not a CI stage.

## Phases
Each phase is its own branch and pull request, reviewed and merged
under the usual rules. Each ends with CI, the smoke test and a gallery
run compared with the previous one. Sizes are rough: small is under
about 30 tool calls, medium about 30 to 80.

1. **Foundations (medium).** Tokens in `theme.py` (the existing `Theme`
   fields keep their names where they mean the same thing), the ttk
   theme, named fonts, `ui/widgets.py`, `tools/ui_gallery.py`, and
   `tools/audit_style.py` in report-only mode. `App` installs the
   theme at startup. No window changes yet, except that the existing
   gallery output is kept as the "before" set.
2. **Main window (medium).** Status bar, explanation panel
   (`assist.py`), ghost strip, board view literals, the Windows menu
   bar on the shared button style and `_Palette` removed, native menu
   colors on Linux, the restart and pause buttons.
3. **Small windows (medium).** Proof, This sitting, Skill ratings,
   This week, Why not?, Preferences, Statistics: `widgets.window`,
   sections, button rows, ttk controls, combo boxes with display names.
4. **Large windows (medium to large).** Replay, Board editor, the
   puzzle windows (Find the move, Flash quiz, Review, Lesson puzzles),
   Lessons, Probability training and Calibration, Charts, Proof graph.
   The smoke test changes where it reads Tk-only options (for example
   `cget("state")` becomes `instate(["disabled"])`).
5. **Canvas colors and enforcement (small to medium).** Board
   highlights, replay verdicts, heatmap, chart series, proof graph
   tiers and `risk_color` move to the muted accent set; check that
   flags, warnings and highlights stay easy to tell apart at every
   zoom level. Turn the style audit to failing, add a line about it to
   `CLAUDE.md`, and put the before/after contact sheets in the pull
   request.

## Status
- **Phase 1 done** (2026-12-21). Tokens and spacing in `ui/theme.py`;
  the ttk theme and named fonts in `ui/style.py`, installed by `App`;
  helpers in `ui/widgets.py`; `tools/ui_gallery.py`,
  `tools/audit_style.py` (report only, in `lint`: 238 findings in 20
  files to start) and `tools/style_sample.py`, a window with one of
  each control for a quick look on any platform. The "before" contact
  sheets are in `docs/style/before/`. No window changed yet.
- **Phase 2 done** (2026-12-21). The main window is on the shared
  style: the status bar's Restart, Undo and Pause are ttk buttons
  (`widgets.button(..., compact=True)`, a new `Compact.TButton` style
  with no vertical padding so two stacked buttons still fit beside two
  lines of text), the status text is `ms5.body`, the explanation panel
  is `widgets.text_panel`, the ghost strip uses `ms5.small`, the board
  cover `ms5.title`, and the keyboard cursor's outline is the new
  `Theme.cursor`. `DarkMenuBar` dropped `_Palette`: its bar and
  drop-down entries are `ttk.Button`s in two new styles,
  `MenuBar.TButton` and `MenuItem.TButton` (flat, on the panel color,
  hover color on mouse-over), so no exemption was needed. Native
  `tk.Menu` takes the theme's colors everywhere but macOS
  (`menus.color_native_menu`). The audit reports nothing for these
  five files (216 findings in 15 files remain). Smoke test: the dark
  menu checks use `ttk.Button` and `instate`.
- **Phase 3 done** (2026-12-21). Proof, This sitting, Skill ratings,
  This week, Why not?, Preferences and Statistics open through
  `widgets.window`, lay out their content in `widgets.section`s and end
  with `widgets.button_row` (Close last). New helpers: `widgets.frame`
  (a plain frame on the background), `widgets.table` (header row in the
  caption color, first column left-aligned, the rest right-aligned, so
  numbers line up in a grid; used by the three Statistics tables) and
  `widgets.list_box` (the proof list, in `ms5.mono` because its columns
  are padded with spaces). Option menus are `widgets.Choice`: the
  rating range, and the goal's kind and level (by display name).
  Preferences' key buttons use the compact style, so the window is
  shorter than before (919 against 985 pixels under Xvfb). It binds
  Escape itself: cancel a capture, otherwise close. The audit reports
  nothing for these seven files (116 findings in 8 files remain).
  Smoke test: the Statistics buttons are `ttk.Button`, the goal's
  target box is found as exactly `ttk.Entry` (a combo box is one too),
  the rating range is set with `Choice.set`, and a new check sends a
  real Escape to Preferences while a key is being captured.
- **Phase 4a done** (2026-12-21). Replay, Board editor, Charts (with
  `chart_canvas.py`) and Proof graph open through `widgets.window`
  (resizable where they were, and not transient: they are windows of
  their own), lay out their content in sections and end with
  `widgets.button_row`. New helpers: `widgets.radio`, `widgets.entry`,
  `widgets.spin_box`, `widgets.Slider` (a `ttk.Scale` over whole
  numbers whose `set` does not call back, since `ttk.Scale.set` runs
  its command) and `Choice.set_options` and `Choice.enable` (the
  editor's saved boards, whose list changes). Replay's toggles moved
  to a second row headed "Show:"; its panels are `text_panel`s. The
  editor's Play is the primary button, beside Proof… and Close. The
  chart canvas draws its text in the named fonts, axis labels in the
  caption color. The audit reports for these files only the Phase 5
  canvas colors: `proof_graph.py`'s `TIER_COLORS`, `EDGE_COLOR` and
  `SELECTED_OUTLINE` (6) and the pending-move outline `#8C929A` in
  `replay_window.py` (1); 52 findings in 5 files remain. Smoke test:
  the editor's buttons and saved-boards choice use `instate`, Charts
  sets its range and mode through `Choice.set`, and a new check drags
  Replay's slider.
- **Phase 4b done** (2026-12-21). Find the move, Flash quiz, Review
  and Lesson puzzles (`puzzle_window.py`), Lessons and Probability
  training with Calibration open through `widgets.window` (not
  transient), with a top row of controls in a first section, the board
  and text in a second, and `widgets.button_row` (Close last;
  Lessons' Puzzles… and drill button, and Probability training's
  Calibration…, sit beside it). Levels are a `widgets.Choice` over the
  new `widgets.LEVELS` (moved from `stats_window.py`). Probability
  training's `tk.Scale` is a `widgets.Slider` (0 to 100) with a
  readout label beside it, since a ttk scale shows no value;
  `show_estimate` moves both without changing the estimate. New
  helper options: `heading(textvariable=...)`, `Slider.enable` and
  `list_box(fixed=False)` (the body font, for Lessons' list of names).
  The audit now reports only the Phase 5 canvas colors, 8 in 3 files:
  `proof_graph.py`'s `TIER_COLORS`, `EDGE_COLOR` and
  `SELECTED_OUTLINE` (6), `replay_window.py`'s pending-move outline
  `#8C929A` (1) and `puzzle_window.py`'s `PICK_COLOR` `#6CA6FF` (1,
  also used by `probability_window.py`). Canvas colors drawn from
  the theme and left for Phase 5: `HIGHLIGHT_SAFE`, `HIGHLIGHT_PREMISE`
  and `HIGHLIGHT_MINE` (graded puzzle outlines), the probability
  overlay's `risk_color`, and the calibration chart's series. Smoke
  test: the slider and Done use `instate`, Lessons' Previous too, the
  quiz's level is set through `Choice.set`, and a new check drags the
  probability slider.
- **Phase 5 done** (2026-12-21). `ui/theme.py` names the muted
  accent set once (`ACCENT`, `SUCCESS`, `CAUTION`, `DANGER`, `PREMISE`,
  `WARNING`, `NEUTRAL`, plus `VIOLET` and `SILVER` for charts); the
  `Theme` fields and every canvas constant draw from it: the
  `HIGHLIGHT_*` layers, `WARN_*`, `REPLAY_*` (with the new
  `REPLAY_PENDING`), `PICK_COLOR`, `CHART_COLORS` and
  `CHART_STREAK_COLORS`, and the proof graph's `TIER_COLORS`,
  `EDGE_COLOR` and `SELECTED_OUTLINE` (moved into the theme).
  `risk_color` blends `SUCCESS` to `CAUTION` to `DANGER`. The heatmap
  is darker, from the accent's hue to the danger's, so clues on it stay
  readable. Flag check warnings are orange (`WARNING`, also the
  over-flagged number's text), which keeps them apart from the red mine
  highlight (CIELAB distance over 30) and the tan flag; the sixth chart
  series is silver instead of a teal too close to green. Checked on a
  board with every overlay at cells of 17, 28 and 56 pixels: each
  outline is at least 3.9:1 against hidden and opened cells, and the
  1-pixel premise outline still reads at 17. The style audit runs with
  `--strict` in `lint` (0 findings) and `CLAUDE.md` says so. Contact
  sheets from `main` and from this phase are in `docs/style/phase5/`,
  with `board_overlays.png` and `palette.png` comparing the canvas
  colors directly.
- The plan is complete.

## Notes for the later phases
- Named fonts are created through Tcl (`font create`): a
  `tkinter.font.Font` object deletes its font when garbage collected.
- In `clam`, a button's border shows only with `relief="raised"`; the
  theme sets matching light and dark colors so it stays flat.
- The Linux CI and this container use Tk's core X11 fonts (no Xft), so
  font sizes in screenshots are approximate there.
- A ttk button gets its width from the style's `width` (clam's
  default is a minimum of about 11 characters); styles for buttons
  that should fit their text set `width=0`.
- A `tk.Listbox` with `exportselection=False` does not get a
  generated `<<ListboxSelect>>` here (the smoke test generates one), so
  `widgets.list_box` keeps the default.
- A `section` frame lays out its heading with `pack`; put a grid in a
  `widgets.frame` inside it.
- `ttk.Scale.set` calls the scale's command; use `widgets.Slider`.
- The large windows pass `transient=False` to `widgets.window`.
- The status bar's buttons are only checked on Linux; on macOS look at
  whether Restart and Undo, stacked, still fit beside two lines of
  status text.

## Risks
- ttk changes some widget APIs the smoke test pokes at (state, values
  of combo boxes). Each phase updates the smoke test with the windows
  it touches.
- `clam` on macOS has not been seen in this project, and CI has no
  macOS smoke run, so macOS gets a manual look from the user at the
  end of Phase 2 and Phase 4.
- Toning down the accents must not cost legibility: highlights and
  warnings must still stand out against hidden and opened cells.
