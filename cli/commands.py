"""The command-line tool's commands.

Usage (``ms5`` once installed, or ``python -m cli``)::

    python -m cli generate expert [--hex] [--seed N] [--click COLUMN,ROW] [--json]
    python -m cli show CODE [--json]
    python -m cli proof CODE [--json]
    python -m cli verify CODE_OR_SAVE

``generate`` makes a level's board and prints its code; ``show`` prints
the board a code names, with its difficulty; ``proof`` lists the proof's
steps in plain language; ``verify`` rebuilds a code's board, or a saved
game's (``.ms5.json``), and checks its proof with the independent
checker, exiting 1 when it fails. Cells are named as in the app, by
1-based column and row. ``--json`` prints one JSON document instead of
text.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

from analysis import cell_name, explain, minimum_clicks
from board import Board
from game.codes import CodeError, layout_code, read_code, request_code
from game.custom import CustomBoard, NotNoGuessError, verify
from game.save import SaveError, loads
from generator import (
    HEX_PRESETS,
    PRESETS,
    GeneratedBoard,
    GenerationRequest,
    Generator,
    Level,
)
from proof import ProofChecker, ProofError
from solver import Rule


class CommandError(Exception):
    """Raised for input the tool cannot use; the message is for the user."""


def run() -> int:
    """Run the command the program was started with (the ``ms5`` script).

    Returns:
        Exit code.
    """
    return main(sys.argv[1:])


def main(argv: Sequence[str], out: TextIO | None = None) -> int:
    """Run one command.

    Args:
        argv: The arguments after the program's name.
        out: Where to print; standard output if omitted.

    Returns:
        Exit code: 0 on success, 1 when verification fails, 2 for
        unusable input.
    """
    stream = out if out is not None else sys.stdout
    args = _parser().parse_args(list(argv))
    try:
        return int(args.run(args, stream))
    except CommandError as error:
        print(f"error: {error}", file=stream)
        return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ms5", description="No-guess Minesweeper boards from the command line."
    )
    commands = parser.add_subparsers(required=True, metavar="COMMAND")
    generate = commands.add_parser("generate", help="make a level's board")
    generate.add_argument("level", choices=[level.value for level in Level])
    generate.add_argument("--seed", type=int, help="generation seed (default: now)")
    generate.add_argument(
        "--click", help="first click as COLUMN,ROW, 1-based (default: the middle)"
    )
    generate.add_argument("--hex", action="store_true", help="a board of hexagons")
    generate.add_argument("--json", action="store_true", help="print JSON")
    generate.set_defaults(run=_generate)
    show = commands.add_parser("show", help="print the board a code names")
    show.add_argument("code")
    show.add_argument("--json", action="store_true", help="print JSON")
    show.set_defaults(run=_show)
    proof = commands.add_parser("proof", help="list a board's proof, explained")
    proof.add_argument("code")
    proof.add_argument("--json", action="store_true", help="print JSON")
    proof.set_defaults(run=_proof)
    check = commands.add_parser("verify", help="check a code's or a save's proof")
    check.add_argument("target", help="a board code or a .ms5.json save")
    check.set_defaults(run=_verify)
    return parser


def _generate(args: argparse.Namespace, out: TextIO) -> int:
    preset = (HEX_PRESETS if args.hex else PRESETS)[Level(args.level)]
    seed = time.time_ns() if args.seed is None else args.seed
    if args.click is None:
        click = (preset.height // 2) * preset.width + preset.width // 2
    else:
        click = _parse_click(args.click, preset.width, preset.height)
    request = GenerationRequest(
        preset.width,
        preset.height,
        preset.mines,
        click,
        preset.difficulty,
        seed=seed,
        hex=preset.hex,
    )
    generated = Generator().generate(request)
    _print_board(generated, _code(generated, None), args.json, out)
    return 0


def _show(args: argparse.Namespace, out: TextIO) -> int:
    generated, custom = _resolve(args.code)
    _print_board(generated, _code(generated, custom), args.json, out)
    return 0


def _proof(args: argparse.Namespace, out: TextIO) -> int:
    generated, _custom = _resolve(args.code)
    grid = generated.board.grid
    steps = []
    for index, step in enumerate(generated.proof.steps, 1):
        explanation = explain(step, grid)
        steps.append(
            {
                "step": index,
                "rule": step.rule.value,
                "tier": int(step.tier),
                "safe": [cell_name(grid, c) for c in sorted(step.safe)],
                "mines": [cell_name(grid, c) for c in sorted(step.mines)],
                "text": explanation.text,
            }
        )
    if args.json:
        first = cell_name(grid, generated.proof.first_click)
        _dump({"first_click": first, "steps": steps}, out)
        return 0
    print(f"Open {cell_name(grid, generated.proof.first_click)} first.", file=out)
    for item in steps:
        print(f"{item['step']:>3}. [{item['rule']}] {item['text']}", file=out)
    return 0


def _verify(args: argparse.Namespace, out: TextIO) -> int:
    target: str = args.target
    path = Path(target)
    try:
        if path.suffix == ".json" or path.is_file():
            try:
                text = path.read_text(encoding="utf-8")
            except OSError as error:
                raise CommandError(f"cannot read {path}: {error}") from error
            game = loads(text, 0.0)
            generated = game.generated
            assert generated is not None  # a loaded game has its board
            what = f"save {path.name}"
        else:
            generated, _custom = _resolve(target)
            what = "code"
        ProofChecker().check(generated.board, generated.proof, generated.request.policy)
    except (SaveError, ProofError) as error:
        print(f"failed: {error}", file=out)
        return 1
    print(
        f"ok: the {what} names a no-guess board; its proof of "
        f"{generated.proof.step_count} steps checks.",
        file=out,
    )
    return 0


def _resolve(code: str) -> tuple[GeneratedBoard, CustomBoard | None]:
    # The board a code names: generated again, or the editor's board checked.
    try:
        target = read_code(code)
    except CodeError as error:
        raise CommandError(str(error)) from error
    if isinstance(target, CustomBoard):
        try:
            return verify(target).generated, target
        except NotNoGuessError as error:
            raise CommandError(f"the board needs a guess: {error}") from error
    return Generator().generate(target), None


def _code(generated: GeneratedBoard, custom: CustomBoard | None) -> str:
    return request_code(generated.request) if custom is None else layout_code(custom)


def _parse_click(text: str, width: int, height: int) -> int:
    try:
        column, row = (int(part) for part in text.split(","))
    except ValueError as error:
        raise CommandError(f"--click takes COLUMN,ROW, not {text!r}") from error
    if not (1 <= column <= width and 1 <= row <= height):
        raise CommandError(f"--click {text} is off the {width} by {height} board")
    return (row - 1) * width + column - 1


def _picture(board: Board) -> list[str]:
    # One line per row: * for a mine, . for an empty cell, else its clue.
    # A hex board's odd rows are indented by half a cell.
    grid = board.grid
    rows = []
    for y in range(grid.height):
        cells = []
        for x in range(grid.width):
            cell = grid.cell(x, y)
            clue = board.clue(cell)
            cells.append(
                "*" if board.is_mine(cell) else "." if clue == 0 else str(clue)
            )
        indent = " " if grid.hex and y % 2 else ""
        rows.append(indent + " ".join(cells))
    return rows


def _print_board(
    generated: GeneratedBoard, code: str, as_json: bool, out: TextIO
) -> None:
    board, grid = generated.board, generated.board.grid
    metrics = generated.metrics()
    data: dict[str, Any] = {
        "code": code,
        "width": grid.width,
        "height": grid.height,
        "hex": grid.hex,
        "mines": board.mine_count,
        "first_click": cell_name(grid, generated.proof.first_click),
        "layout": [cell_name(grid, c) for c in sorted(board.mines)],
        "score": round(metrics.score, 1),
        # Rules are listed easiest first.
        "hardest_rule": next(
            (r.value for r in reversed(Rule) if metrics.steps_by_rule.get(r)), None
        ),
        "steps": generated.proof.step_count,
        "steps_by_rule": {
            rule.value: n for rule, n in metrics.steps_by_rule.items() if n
        },
        "minimum_clicks": minimum_clicks(board),
        "picture": _picture(board),
    }
    if as_json:
        _dump(data, out)
        return
    rules = ", ".join(f"{rule} {n}" for rule, n in data["steps_by_rule"].items())
    print(f"Code: {code}", file=out)
    shape = ", hexagons" if grid.hex else ""
    print(
        f"{grid.width} by {grid.height}{shape}, {board.mine_count} mines; "
        f"first click {data['first_click']}",
        file=out,
    )
    print(
        f"Score {data['score']}; {data['steps']} proof steps ({rules}); "
        f"at least {data['minimum_clicks']} clicks",
        file=out,
    )
    print("", file=out)
    for line in data["picture"]:
        print(line, file=out)


def _dump(data: object, out: TextIO) -> None:
    print(json.dumps(data, indent=1, default=str), file=out)
