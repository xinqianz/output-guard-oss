"""Tests for the layered config loader (TASK_config_loader).

Covers each decision point Q1-Q8 from the analyst phase:

- Q1 search path order
- Q2 env whitelist scope
- Q3 env naming convention + bool parsing
- Q4 Python API surface (load_config + Guard.from_config)
- Q5 default filename (output-guard.yaml)
- Q6 disable-judge via env (yaml + CLI covered in test_cli_golden.py)
- Q7 shallow merge + missing-yaml = warning, not error
- Q8 hard cut: legacy guard.yaml is NOT auto-recognised
"""
from __future__ import annotations

import os
import warnings
from pathlib import Path
from typing import Iterator

import pytest

from output_guard import Guard, load_config
from output_guard.config import (
    DEFAULT_CONFIG_FILENAME,
    LEGACY_CONFIG_FILENAME,
    ENV_OVERRIDE_REGISTRY,
)
from output_guard.config.models import env_names, parse_bool

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_RULE_ONLY_YAML = """
name: test-guard
layers:
  rule:
    schema:
      answer:
        type: str
        min_length: 1
"""


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Strip every OUTPUT_GUARD_* env var so each test starts pristine."""
    for key in list(os.environ):
        if key.startswith("OUTPUT_GUARD_"):
            monkeypatch.delenv(key, raising=False)
    yield


# ---------------------------------------------------------------------------
# Q1 · search path order
# ---------------------------------------------------------------------------


def test_q1_explicit_path_wins_over_cwd(tmp_path: Path, clean_env) -> None:
    cwd_yaml = tmp_path / DEFAULT_CONFIG_FILENAME
    cwd_yaml.write_text("name: cwd-guard\n", encoding="utf-8")

    explicit_yaml = tmp_path / "explicit.yaml"
    explicit_yaml.write_text("name: explicit-guard\n", encoding="utf-8")

    cfg = load_config(explicit_yaml, cwd=tmp_path)
    assert cfg["name"] == "explicit-guard"


def test_q1_cwd_picked_when_no_explicit(tmp_path: Path, clean_env) -> None:
    yaml_path = tmp_path / DEFAULT_CONFIG_FILENAME
    yaml_path.write_text("name: cwd-guard\n", encoding="utf-8")

    cfg = load_config(cwd=tmp_path)
    assert cfg["name"] == "cwd-guard"


def test_q1_project_root_via_pyproject_anchor(tmp_path: Path, clean_env) -> None:
    """When CWD has no yaml, walk up to the pyproject.toml anchor."""
    project_root = tmp_path / "proj"
    sub = project_root / "src" / "deep"
    sub.mkdir(parents=True)
    (project_root / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
    (project_root / DEFAULT_CONFIG_FILENAME).write_text("name: root-guard\n", encoding="utf-8")

    cfg = load_config(cwd=sub)
    assert cfg["name"] == "root-guard"


def test_q1_project_root_via_git_anchor(tmp_path: Path, clean_env) -> None:
    project_root = tmp_path / "proj"
    sub = project_root / "lib"
    sub.mkdir(parents=True)
    (project_root / ".git").mkdir()  # bare directory is enough for the marker
    (project_root / DEFAULT_CONFIG_FILENAME).write_text("name: git-root\n", encoding="utf-8")

    cfg = load_config(cwd=sub)
    assert cfg["name"] == "git-root"


# ---------------------------------------------------------------------------
# Q5 · default filename + Q8 · hard cut on legacy name
# ---------------------------------------------------------------------------


def test_q5_default_filename_constant() -> None:
    assert DEFAULT_CONFIG_FILENAME == "output-guard.yaml"


def test_q8_legacy_guard_yaml_not_auto_recognised(
    tmp_path: Path,
    clean_env,
) -> None:
    """A bare legacy guard.yaml in CWD must not be picked up by search."""
    (tmp_path / LEGACY_CONFIG_FILENAME).write_text("name: legacy\n", encoding="utf-8")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        cfg = load_config(cwd=tmp_path)

    assert cfg == {}
    # The miss warning should mention the legacy name so migrating users see it.
    assert any(LEGACY_CONFIG_FILENAME in str(w.message) for w in caught)


# ---------------------------------------------------------------------------
# Q7 · merge semantics + missing yaml behaviour
# ---------------------------------------------------------------------------


def test_q7_missing_yaml_warns_returns_empty(tmp_path: Path, clean_env) -> None:
    """No yaml anywhere → UserWarning + empty dict, not FileNotFoundError."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        cfg = load_config(cwd=tmp_path)

    assert cfg == {}
    assert any(issubclass(w.category, UserWarning) for w in caught)


def test_q7_explicit_missing_path_raises(tmp_path: Path, clean_env) -> None:
    """Explicit path that doesn't exist is a hard error (different intent)."""
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "does-not-exist.yaml")


def test_q7_shallow_merge_preserves_yaml_siblings(
    tmp_path: Path,
    clean_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Env override of layers.judge.enabled must NOT clobber layers.rule."""
    yaml_path = tmp_path / DEFAULT_CONFIG_FILENAME
    yaml_path.write_text(
        """
name: merge-test
layers:
  rule:
    schema:
      answer: {type: str, min_length: 1}
  judge:
    model: gpt-4o-mini
    criteria:
      - {name: c1, prompt: 'p1'}
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("OUTPUT_GUARD_JUDGE_ENABLED", "0")

    cfg = load_config(cwd=tmp_path)

    assert cfg["layers"]["rule"]["schema"]["answer"]["type"] == "str"
    assert cfg["layers"]["judge"]["enabled"] is False
    # Existing judge.model / criteria must survive.
    assert cfg["layers"]["judge"]["model"] == "gpt-4o-mini"
    assert cfg["layers"]["judge"]["criteria"][0]["name"] == "c1"


def test_q7_shallow_merge_does_not_recurse_into_lists(
    tmp_path: Path,
    clean_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sanity: env can't reach into layers.judge.criteria — by registry design."""
    yaml_path = tmp_path / DEFAULT_CONFIG_FILENAME
    yaml_path.write_text(_RULE_ONLY_YAML, encoding="utf-8")

    # Even an attacker-shaped name shouldn't punch through; it just warns.
    monkeypatch.setenv("OUTPUT_GUARD_LAYERS__JUDGE__CRITERIA__0__PROMPT", "evil")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        cfg = load_config(cwd=tmp_path)

    assert "layers" in cfg
    assert "judge" not in cfg["layers"]  # nothing injected
    assert any("Unrecognised environment variable" in str(w.message) for w in caught)


# ---------------------------------------------------------------------------
# Q2 · env whitelist scope (negative + positive)
# ---------------------------------------------------------------------------


def test_q2_whitelist_runtime_switches_only(clean_env) -> None:
    """The registry must keep the documented narrow scope."""
    paths = {spec.yaml_path for spec in ENV_OVERRIDE_REGISTRY}
    assert paths == {
        "run_all",
        "layers.judge.enabled",
        "layers.judge.model",
        "layers.judge.base_url",
        "log_level",
    }


def test_q2_no_openai_creds_in_registry() -> None:
    """OPENAI_API_KEY / OPENAI_BASE_URL belong to the SDK, not us."""
    names = env_names()
    assert "OPENAI_API_KEY" not in names
    assert "OPENAI_BASE_URL" not in names


# ---------------------------------------------------------------------------
# Q3 · env naming + bool parsing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("raw,expected", [
    ("1", True), ("true", True), ("TRUE", True), ("yes", True), ("on", True),
    ("0", False), ("false", False), ("FALSE", False), ("no", False), ("off", False),
])
def test_q3_bool_parsing_canonical_spellings(raw: str, expected: bool) -> None:
    assert parse_bool(raw, env_name="OUTPUT_GUARD_TEST") is expected


def test_q3_bool_parsing_rejects_garbage() -> None:
    with pytest.raises(ValueError, match="OUTPUT_GUARD_TEST"):
        parse_bool("maybe", env_name="OUTPUT_GUARD_TEST")


def test_q3_dotted_upper_naming_consistency() -> None:
    """All registered env names follow OUTPUT_GUARD_<UPPER> shape."""
    for spec in ENV_OVERRIDE_REGISTRY:
        assert spec.env_name.startswith("OUTPUT_GUARD_")
        assert spec.env_name == spec.env_name.upper()


def test_q3_unknown_output_guard_var_warns(
    tmp_path: Path,
    clean_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OUTPUT_GUARD_TYPO_ENABLED", "1")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        load_config(cwd=tmp_path)
    assert any("OUTPUT_GUARD_TYPO_ENABLED" in str(w.message) for w in caught)


# ---------------------------------------------------------------------------
# Q4 · Python API surface
# ---------------------------------------------------------------------------


def test_q4_load_config_returns_plain_dict(tmp_path: Path, clean_env) -> None:
    yaml_path = tmp_path / DEFAULT_CONFIG_FILENAME
    yaml_path.write_text(_RULE_ONLY_YAML, encoding="utf-8")
    cfg = load_config(cwd=tmp_path)
    assert isinstance(cfg, dict)
    assert cfg["name"] == "test-guard"


def test_q4_guard_from_config_builds_pipeline(tmp_path: Path, clean_env) -> None:
    yaml_path = tmp_path / DEFAULT_CONFIG_FILENAME
    yaml_path.write_text(_RULE_ONLY_YAML, encoding="utf-8")
    cfg = load_config(cwd=tmp_path)
    guard = Guard.from_config(cfg)
    verdict = guard.evaluate({"answer": "hi"})
    assert verdict.passed is True


def test_q4_from_yaml_still_works_thin_wrapper(tmp_path: Path, clean_env) -> None:
    """Backwards compat: existing Guard.from_yaml(path) usage must not break."""
    yaml_path = tmp_path / DEFAULT_CONFIG_FILENAME
    yaml_path.write_text(_RULE_ONLY_YAML, encoding="utf-8")
    guard = Guard.from_yaml(yaml_path)
    assert guard.evaluate({"answer": "hi"}).passed is True


def test_q4_programmatic_override_after_load(tmp_path: Path, clean_env) -> None:
    """The "configparser/Django settings" use-case from the user brief."""
    yaml_path = tmp_path / DEFAULT_CONFIG_FILENAME
    yaml_path.write_text(_RULE_ONLY_YAML, encoding="utf-8")
    cfg = load_config(cwd=tmp_path)
    cfg["run_all"] = True
    # Sanity: first Guard built from the modified cfg reads run_all.
    assert Guard.from_config(cfg)._default_run_all is True  # type: ignore[attr-defined]
    # Now make rule fail + verify run_all really propagated via the pipeline.
    cfg2 = load_config(cwd=tmp_path)
    cfg2["run_all"] = True
    cfg2["layers"]["rule"]["schema"]["answer"]["min_length"] = 100
    guard2 = Guard.from_config(cfg2)
    verdict = guard2.evaluate({"answer": "x"})
    assert verdict.passed is False
    # No skipped layers (because run_all forces every one to run; here only rule
    # is configured but the default-flow path is still exercised).
    assert all(not lv.skipped for lv in verdict.layers)


# ---------------------------------------------------------------------------
# Q6 · disable-judge via env (yaml + CLI covered elsewhere)
# ---------------------------------------------------------------------------


def test_q6_env_disables_judge_layer_construction(
    tmp_path: Path,
    clean_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    yaml_path = tmp_path / DEFAULT_CONFIG_FILENAME
    yaml_path.write_text(
        """
name: judge-off
layers:
  rule:
    schema:
      answer: {type: str, min_length: 1}
  judge:
    model: gpt-4o-mini
    criteria:
      - {name: c1, prompt: 'p1'}
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("OUTPUT_GUARD_JUDGE_ENABLED", "0")

    cfg = load_config(cwd=tmp_path)
    guard = Guard.from_config(cfg)

    layer_names = [layer.name for layer in guard._layers]  # type: ignore[attr-defined]
    assert "judge" not in layer_names
    assert "rule" in layer_names


def test_q6_yaml_alone_disables_judge(tmp_path: Path, clean_env) -> None:
    """layers.judge.enabled: false in yaml — no env, no CLI involvement."""
    yaml_path = tmp_path / DEFAULT_CONFIG_FILENAME
    yaml_path.write_text(
        """
name: judge-off-yaml
layers:
  rule:
    schema:
      answer: {type: str, min_length: 1}
  judge:
    enabled: false
    model: gpt-4o-mini
    criteria:
      - {name: c1, prompt: 'p1'}
""",
        encoding="utf-8",
    )
    cfg = load_config(cwd=tmp_path)
    guard = Guard.from_config(cfg)
    layer_names = [layer.name for layer in guard._layers]  # type: ignore[attr-defined]
    assert "judge" not in layer_names


# ---------------------------------------------------------------------------
# run_all top-level field
# ---------------------------------------------------------------------------


def test_run_all_top_level_field_propagated(tmp_path: Path, clean_env) -> None:
    yaml_path = tmp_path / DEFAULT_CONFIG_FILENAME
    yaml_path.write_text(
        """
run_all: true
name: run-all-test
layers:
  rule:
    schema:
      answer: {type: str, min_length: 1}
""",
        encoding="utf-8",
    )
    cfg = load_config(cwd=tmp_path)
    guard = Guard.from_config(cfg)
    assert guard._default_run_all is True  # type: ignore[attr-defined]


def test_run_all_via_env(
    tmp_path: Path,
    clean_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    yaml_path = tmp_path / DEFAULT_CONFIG_FILENAME
    yaml_path.write_text(_RULE_ONLY_YAML, encoding="utf-8")
    monkeypatch.setenv("OUTPUT_GUARD_RUN_ALL", "true")

    cfg = load_config(cwd=tmp_path)
    guard = Guard.from_config(cfg)
    assert guard._default_run_all is True  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# JudgeLayerConfig.base_url propagation (S4 wiring + Q3 env_name)
# ---------------------------------------------------------------------------


def test_judge_base_url_via_env(
    tmp_path: Path,
    clean_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    yaml_path = tmp_path / DEFAULT_CONFIG_FILENAME
    yaml_path.write_text(
        """
name: base-url-test
layers:
  rule:
    schema:
      answer: {type: str, min_length: 1}
  judge:
    model: gpt-4o-mini
    criteria:
      - {name: c1, prompt: 'p1'}
""",
        encoding="utf-8",
    )
    monkeypatch.setenv(
        "OUTPUT_GUARD_JUDGE_BASE_URL", "https://my-vllm.local/v1"
    )

    cfg = load_config(cwd=tmp_path)
    assert cfg["layers"]["judge"]["base_url"] == "https://my-vllm.local/v1"


def test_judge_base_url_default_none() -> None:
    """JudgeLayerConfig.base_url defaults to None — backward compatible."""
    from output_guard.layers.judge import JudgeLayerConfig

    cfg = JudgeLayerConfig.model_validate(
        {
            "model": "gpt-4o-mini",
            "criteria": [{"name": "c1", "prompt": "p"}],
        }
    )
    assert cfg.base_url is None
    assert cfg.enabled is True
