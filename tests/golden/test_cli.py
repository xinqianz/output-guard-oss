"""CLI smoke tests for ``output-guard golden``."""
from __future__ import annotations

import json
from pathlib import Path
from textwrap import dedent

from typer.testing import CliRunner

from output_guard.cli.main import app

runner = CliRunner()


def _write_guard(path: Path, *, min_length: int = 1) -> None:
    path.write_text(
        dedent(
            f"""\
            name: cli-test-guard
            layers:
              rule:
                schema:
                  answer:
                    type: str
                    min_length: {min_length}
                  confidence:
                    type: float
                    ge: 0.0
                    le: 1.0
            """
        ),
        encoding="utf-8",
    )


def _write_input(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_cli_help_does_not_crash() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "golden" in result.stdout


def test_cli_golden_record_happy_path(tmp_path: Path) -> None:
    yaml_path = tmp_path / "guard.yaml"
    _write_guard(yaml_path)
    input_path = tmp_path / "input.json"
    _write_input(input_path, {"answer": "hi", "confidence": 0.5})
    jsonl = tmp_path / "r.jsonl"

    result = runner.invoke(
        app,
        [
            "golden",
            "record",
            str(jsonl),
            "--guard",
            str(yaml_path),
            "--input",
            str(input_path),
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert "recorded:" in result.stdout
    assert jsonl.exists() and jsonl.read_text(encoding="utf-8").strip()


def test_cli_golden_verify_matches_exits_zero(tmp_path: Path) -> None:
    yaml_path = tmp_path / "guard.yaml"
    _write_guard(yaml_path)
    input_path = tmp_path / "input.json"
    _write_input(input_path, {"answer": "hi", "confidence": 0.5})
    jsonl = tmp_path / "r.jsonl"

    record_result = runner.invoke(
        app,
        ["golden", "record", str(jsonl), "--guard", str(yaml_path), "--input", str(input_path)],
    )
    assert record_result.exit_code == 0

    verify_result = runner.invoke(
        app, ["golden", "verify", str(jsonl), "--guard", str(yaml_path)]
    )
    assert verify_result.exit_code == 0, verify_result.stdout
    assert "matched=1" in verify_result.stdout
    assert "regressions=0" in verify_result.stdout


def test_cli_golden_verify_regression_exits_nonzero(tmp_path: Path) -> None:
    yaml_path = tmp_path / "guard.yaml"
    _write_guard(yaml_path, min_length=1)
    input_path = tmp_path / "input.json"
    _write_input(input_path, {"answer": "hi", "confidence": 0.5})
    jsonl = tmp_path / "r.jsonl"

    runner.invoke(
        app,
        ["golden", "record", str(jsonl), "--guard", str(yaml_path), "--input", str(input_path)],
    )
    # Tighten to force regression
    _write_guard(yaml_path, min_length=100)

    verify_result = runner.invoke(
        app, ["golden", "verify", str(jsonl), "--guard", str(yaml_path)]
    )
    assert verify_result.exit_code == 1
    assert "regressions=1" in verify_result.stdout
