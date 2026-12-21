from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from cli import commands, main
from game.codes import layout_code, request_code
from game.game import Game
from game.save import dumps
from generator import PRESETS, GenerationRequest, Generator, Level
from tests.game.test_custom import GLOBAL, PAIR


def run(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    code = main(list(argv), out)
    return code, out.getvalue()


def _code(level: Level = Level.BEGINNER, seed: int = 5) -> str:
    p = PRESETS[level]
    click = (p.height // 2) * p.width + p.width // 2
    return request_code(
        GenerationRequest(p.width, p.height, p.mines, click, p.difficulty, seed=seed)
    )


def test_generate_prints_the_code_and_the_board() -> None:
    status, text = run("generate", "beginner", "--seed", "5")
    assert status == 0
    lines = text.splitlines()
    assert lines[0] == f"Code: {_code()}"
    assert lines[1] == "9 by 9, 10 mines; first click (5, 5)"
    assert lines[2].startswith("Score ") and "Zero" in lines[2]
    picture = lines[4:]
    assert len(picture) == 9 and sum(line.count("*") for line in picture) == 10


def test_generate_takes_a_first_click_and_prints_json() -> None:
    status, text = run("generate", "expert", "--seed", "3", "--click", "1,1", "--json")
    assert status == 0
    data = json.loads(text)
    assert data["first_click"] == "(1, 1)" and data["mines"] == 99
    assert data["hardest_rule"] in {"Region", "Global"}
    assert len(data["layout"]) == 99 and data["minimum_clicks"] >= 1
    assert sum(data["steps_by_rule"].values()) == data["steps"]


def test_generate_defaults_to_a_new_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("cli.commands.time.time_ns", lambda: 5)
    assert (
        run("generate", "beginner")[1] == run("generate", "beginner", "--seed", "5")[1]
    )


@pytest.mark.parametrize(
    ("click", "message"),
    [
        ("5", "takes COLUMN,ROW"),
        ("a,b", "takes COLUMN,ROW"),
        ("10,1", "off the 9 by 9"),
    ],
)
def test_a_bad_click_is_refused(click: str, message: str) -> None:
    status, text = run("generate", "beginner", "--click", click)
    assert status == 2 and message in text and text.startswith("error: ")


def test_show_prints_the_board_a_code_names() -> None:
    assert run("show", _code())[1] == run("generate", "beginner", "--seed", "5")[1]


def test_show_reads_a_layout_code() -> None:
    status, text = run("show", layout_code(GLOBAL), "--json")
    data = json.loads(text)
    assert status == 0 and data["code"] == layout_code(GLOBAL)
    assert data["hardest_rule"] == "Global"


def test_show_refuses_a_bad_code_and_a_guessing_board() -> None:
    status, text = run("show", "MS5-0000")
    assert status == 2 and "incomplete" in text
    status, text = run("show", layout_code(PAIR))
    assert status == 2 and "needs a guess" in text


def test_proof_lists_explained_steps() -> None:
    status, text = run("proof", layout_code(GLOBAL))
    lines = text.splitlines()
    assert status == 0 and lines[0] == "Open (1, 4) first."
    assert any("[Global]" in line for line in lines[1:])
    status, text = run("proof", layout_code(GLOBAL), "--json")
    data = json.loads(text)
    assert data["first_click"] == "(1, 4)"
    assert {s["rule"] for s in data["steps"]} >= {"Global"}
    assert data["steps"][0]["step"] == 1


def test_verify_checks_a_code() -> None:
    status, text = run("verify", _code(Level.INTERMEDIATE))
    assert status == 0 and text.startswith("ok: the code names a no-guess board")


def _save(tmp_path: Path) -> Path:
    p = PRESETS[Level.BEGINNER]
    game = Game.for_preset(p, seed=11, generator=Generator())
    game.reveal(40, 1.0)
    path = tmp_path / "game.ms5.json"
    path.write_text(dumps(game, 2.0), encoding="utf-8")
    return path


def test_verify_checks_a_save(tmp_path: Path) -> None:
    status, text = run("verify", str(_save(tmp_path)))
    assert status == 0 and "the save game.ms5.json names" in text


def test_verify_fails_on_a_tampered_save(tmp_path: Path) -> None:
    path = _save(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["layout"] = [*data["layout"][1:], data["layout"][0] + 1]
    path.write_text(json.dumps(data), encoding="utf-8")
    status, text = run("verify", str(path))
    assert status == 1 and text.startswith("failed: ")


def test_verify_fails_on_a_proof_the_checker_rejects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from proof import ProofError

    def reject(*_args: object) -> None:
        raise ProofError("bad step")

    monkeypatch.setattr("cli.commands.ProofChecker.check", reject)
    status, text = run("verify", _code())
    assert status == 1 and text == "failed: bad step\n"


def test_verify_reports_a_missing_save(tmp_path: Path) -> None:
    status, text = run("verify", str(tmp_path / "missing.ms5.json"))
    assert status == 2 and "cannot read" in text


def test_run_reads_the_program_arguments(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.argv", ["ms5", "show", _code()])
    assert commands.run() == 0
    assert capsys.readouterr().out.startswith("Code: ")


def test_the_module_runs_as_a_program(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import runpy

    monkeypatch.setattr("sys.argv", ["cli", "show", _code()])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("cli", run_name="__main__")
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.startswith("Code: ")


def test_generate_makes_hex_boards() -> None:
    status, text = run("generate", "beginner", "--hex", "--seed", "2")
    lines = text.splitlines()
    assert status == 0 and lines[1] == "9 by 9, hexagons, 10 mines; first click (5, 5)"
    assert lines[5].startswith(" ") and not lines[4].startswith(" ")
    code = lines[0].removeprefix("Code: ")
    assert run("show", code)[1] == text
    assert json.loads(run("show", code, "--json")[1])["hex"] is True
