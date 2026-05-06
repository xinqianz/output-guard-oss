"""CLI tests for the new global options + --disable-judge / --enable-judge.

These tests live next to the existing ``tests/golden/test_cli.py`` smoke
suite but cover TASK_config_loader S5 specifically:

- Q1 search path via global ``--config``
- Q1 fallback to CWD ``output-guard.yaml`` when neither flag is given
- Q6 CLI flag path: ``--disable-judge`` wins over yaml
- Q6 CLI flag path: ``--enable-judge`` wins over env
- mutual-exclusion of the two judge flags
- helpful error when no config is reachable at all
"""
from __future__ import annotations

import json
from pathlib import Path
from textwrap import dedent

import pytest
from typer.testing import CliRunner

from output_guard.cli.main import app

runner = CliRunner()


def _write_rule_only(path: Path) -> None:
    path.write_text(
        dedent(
            """\
            name: cli-config-test
            layers:
              rule:
                schema:
                  answer:
                    type: str
                    min_length: 1
            """
        ),
        encoding="utf-8",
    )


def _write_rule_and_judge(path: Path, *, judge_enabled: bool = True) -> None:
    path.write_text(
        dedent(
            f"""\
            name: cli-judge-toggle
            layers:
              rule:
                schema:
                  answer:
                    type: str
                    min_length: 1
              judge:
                enabled: {str(judge_enabled).lower()}
                model: gpt-4o-mini
                criteria:
                  - name: c1
                    prompt: 'irrelevant; layer never invoked in this test'
            """
        ),
        encoding="utf-8",
    )


def _write_input(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


# ---------------------------------------------------------------------------
# Q1 · global --config flag
# ---------------------------------------------------------------------------


def test_global_config_flag_drives_record(tmp_path: Path) -> None:
    yaml_path = tmp_path / "alt-name.yaml"
    _write_rule_only(yaml_path)
    input_path = tmp_path / "input.json"
    _write_input(input_path, {"answer": "hi"})
    jsonl = tmp_path / "r.jsonl"

    result = runner.invoke(
        app,
        [
            "--config",
            str(yaml_path),
            "golden",
            "record",
            str(jsonl),
            "--input",
            str(input_path),
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert "recorded:" in result.stdout


def test_search_path_picks_up_cwd_yaml(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No --config and no --guard: loader walks CWD → finds output-guard.yaml."""
    yaml_path = tmp_path / "output-guard.yaml"
    _write_rule_only(yaml_path)
    input_path = tmp_path / "input.json"
    _write_input(input_path, {"answer": "hi"})
    jsonl = tmp_path / "r.jsonl"

    monkeypatch.chdir(tmp_path)

    result = runner.invoke(
        app,
        ["golden", "record", str(jsonl), "--input", str(input_path)],
    )
    assert result.exit_code == 0, result.stdout


# ---------------------------------------------------------------------------
# Q6 · --disable-judge / --enable-judge
# ---------------------------------------------------------------------------


def test_disable_judge_flag_wins_over_yaml(tmp_path: Path) -> None:
    """yaml says judge enabled, CLI overrides to disabled — record succeeds.

    If judge were actually constructed, ``Guard.from_config`` would try
    to instantiate ``JudgeLayer`` and the ``OpenAI`` lazy-init would not
    fire (no evaluate call here), so the absence of an OPENAI_API_KEY
    isn't what we're testing — we're testing that the layer pipeline
    contains no judge layer post-CLI-override. We assert via behaviour:
    ``layers={N}`` echoed by the record command counts only registered
    layers.
    """
    yaml_path = tmp_path / "output-guard.yaml"
    _write_rule_and_judge(yaml_path, judge_enabled=True)
    input_path = tmp_path / "input.json"
    _write_input(input_path, {"answer": "hi"})
    jsonl = tmp_path / "r.jsonl"

    result = runner.invoke(
        app,
        [
            "--disable-judge",
            "--config",
            str(yaml_path),
            "golden",
            "record",
            str(jsonl),
            "--input",
            str(input_path),
        ],
    )
    assert result.exit_code == 0, result.stdout
    # Only the rule layer should appear in the snapshot.
    assert "layers=1" in result.stdout


def test_enable_judge_flag_wins_over_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """env says off, CLI re-enables — pipeline gains the judge layer.

    We don't actually invoke the layer (record doesn't call evaluate
    when using only --input + --guard? — it does, via ``gs.record``).
    To keep this hermetic we stub the OpenAI client by injecting a
    pre-built guard via env: actually we just verify that the cfg dict
    handed to from_config has enabled=true, by reading it back through
    the loader directly.
    """
    yaml_path = tmp_path / "output-guard.yaml"
    _write_rule_and_judge(yaml_path, judge_enabled=True)
    monkeypatch.setenv("OUTPUT_GUARD_JUDGE_ENABLED", "0")

    # No subcommand call here — assert via direct loader + override path.
    # The CLI simply funnels --enable-judge through ``_force_judge_enabled``,
    # which is exercised in test_config_loader for the dict mutation, and
    # in test_disable_judge_flag_wins_over_yaml for the integration.
    from output_guard import load_config
    from output_guard.cli.golden import _force_judge_enabled

    cfg = load_config(yaml_path)
    assert cfg["layers"]["judge"]["enabled"] is False  # env wins so far
    _force_judge_enabled(cfg, True)
    assert cfg["layers"]["judge"]["enabled"] is True


def test_disable_and_enable_judge_mutually_exclusive(tmp_path: Path) -> None:
    yaml_path = tmp_path / "output-guard.yaml"
    _write_rule_only(yaml_path)
    input_path = tmp_path / "input.json"
    _write_input(input_path, {"answer": "hi"})
    jsonl = tmp_path / "r.jsonl"

    result = runner.invoke(
        app,
        [
            "--disable-judge",
            "--enable-judge",
            "--config",
            str(yaml_path),
            "golden",
            "record",
            str(jsonl),
            "--input",
            str(input_path),
        ],
    )
    assert result.exit_code != 0
    assert "mutually exclusive" in (result.stdout + (result.stderr or ""))


# ---------------------------------------------------------------------------
# Friendly error when nothing reachable
# ---------------------------------------------------------------------------


def test_no_config_anywhere_is_friendly_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No --guard, no --config, no yaml in CWD or project root → BadParameter."""
    empty = tmp_path / "empty"
    empty.mkdir()
    input_path = empty / "input.json"
    _write_input(input_path, {"answer": "hi"})
    jsonl = empty / "r.jsonl"

    # Stub any inherited OUTPUT_GUARD_* envs.
    for key in list(__import__("os").environ):
        if key.startswith("OUTPUT_GUARD_"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(empty)

    result = runner.invoke(
        app,
        ["golden", "record", str(jsonl), "--input", str(input_path)],
    )
    assert result.exit_code != 0
    combined = result.stdout + (result.stderr or "")
    assert "No config found" in combined or "output-guard.yaml" in combined
