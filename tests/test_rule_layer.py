"""Tests for the Rule layer · MVP baseline (each core constraint 1 pass + 1 fail)."""
from __future__ import annotations

from pathlib import Path

import pytest

from output_guard import Guard, GuardVerdict, LayerVerdict, RuleError
from output_guard.layers.rule import RuleLayer, RuleLayerConfig

FIXTURE_DIR = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _layer(schema: dict) -> RuleLayer:
    return RuleLayer(RuleLayerConfig(schema=schema))


def _errors_of(v: LayerVerdict, error_type: str) -> list[RuleError]:
    return [e for e in v.errors if e.error_type == error_type]


# ---------------------------------------------------------------------------
# Type checks · each type 1 pass + 1 fail
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "ty, good, bad",
    [
        ("str", "hello", 42),
        ("int", 3, "three"),
        ("float", 1.5, "1.5"),
        ("bool", True, "yes"),
        ("list", [1, 2], "not a list"),
        ("dict", {"k": 1}, ["nope"]),
    ],
)
def test_type_pass_and_fail(ty, good, bad):
    layer = _layer({"x": {"type": ty}})

    v_ok = layer.evaluate({"x": good})
    assert v_ok.passed, f"{ty} good value rejected: {v_ok.errors}"

    v_bad = layer.evaluate({"x": bad})
    assert not v_bad.passed
    assert _errors_of(v_bad, "type_error")


# ---------------------------------------------------------------------------
# required
# ---------------------------------------------------------------------------

def test_required_pass():
    layer = _layer({"x": {"type": "str"}})
    assert layer.evaluate({"x": "hi"}).passed


def test_required_fail():
    layer = _layer({"x": {"type": "str"}})
    v = layer.evaluate({})
    assert not v.passed
    assert _errors_of(v, "required")


def test_optional_absent_passes():
    layer = _layer({"x": {"type": "str", "required": False}})
    assert layer.evaluate({}).passed


# ---------------------------------------------------------------------------
# min_length / max_length · str and list
# ---------------------------------------------------------------------------

def test_min_length_str_pass_fail():
    layer = _layer({"s": {"type": "str", "min_length": 3}})
    assert layer.evaluate({"s": "abcd"}).passed
    v = layer.evaluate({"s": "ab"})
    assert not v.passed
    assert _errors_of(v, "min_length")


def test_max_length_str_pass_fail():
    layer = _layer({"s": {"type": "str", "max_length": 3}})
    assert layer.evaluate({"s": "abc"}).passed
    v = layer.evaluate({"s": "abcd"})
    assert not v.passed
    assert _errors_of(v, "max_length")


def test_min_length_list_pass_fail():
    layer = _layer({"xs": {"type": "list", "min_length": 2}})
    assert layer.evaluate({"xs": [1, 2]}).passed
    v = layer.evaluate({"xs": [1]})
    assert not v.passed
    assert _errors_of(v, "min_length")


def test_max_length_list_pass_fail():
    layer = _layer({"xs": {"type": "list", "max_length": 2}})
    assert layer.evaluate({"xs": [1, 2]}).passed
    v = layer.evaluate({"xs": [1, 2, 3]})
    assert not v.passed
    assert _errors_of(v, "max_length")


# ---------------------------------------------------------------------------
# ge / le / gt / lt
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "constraint, key, good, bad",
    [
        ({"ge": 0.0}, "ge", 0.0, -0.1),
        ({"le": 1.0}, "le", 1.0, 1.1),
        ({"gt": 0.0}, "gt", 0.1, 0.0),
        ({"lt": 1.0}, "lt", 0.9, 1.0),
    ],
)
def test_numeric_constraints(constraint, key, good, bad):
    layer = _layer({"n": {"type": "float", **constraint}})
    assert layer.evaluate({"n": good}).passed
    v = layer.evaluate({"n": bad})
    assert not v.passed
    assert _errors_of(v, key)


# ---------------------------------------------------------------------------
# enum
# ---------------------------------------------------------------------------

def test_enum_pass_fail():
    layer = _layer({"c": {"type": "str", "enum": ["a", "b"]}})
    assert layer.evaluate({"c": "a"}).passed
    v = layer.evaluate({"c": "z"})
    assert not v.passed
    assert _errors_of(v, "enum")


# ---------------------------------------------------------------------------
# regex
# ---------------------------------------------------------------------------

def test_regex_pass_fail():
    layer = _layer({"id": {"type": "str", "regex": r"^[A-Z]{3}-\d+$"}})
    assert layer.evaluate({"id": "ABC-123"}).passed
    v = layer.evaluate({"id": "abc-123"})
    assert not v.passed
    assert _errors_of(v, "regex")


# ---------------------------------------------------------------------------
# FieldSpec · unknown key rejected at config time (typo guard)
# ---------------------------------------------------------------------------

def test_unknown_fieldspec_key_rejected_at_config_time():
    with pytest.raises(Exception):  # pydantic ValidationError
        RuleLayerConfig(schema={"x": {"type": "str", "min_len": 3}})


# ---------------------------------------------------------------------------
# Guard integration · from_yaml + evaluate
# ---------------------------------------------------------------------------

def test_guard_from_yaml_all_pass():
    guard = Guard.from_yaml(FIXTURE_DIR / "output_guard_minimal.yaml")
    v = guard.evaluate(
        {
            "answer": "Paris",
            "confidence": 0.92,
            "category": "fact",
            "tags": ["geo", "qa"],
        }
    )
    assert isinstance(v, GuardVerdict)
    assert v.passed is True
    assert v.layers[0].passed is True
    assert v.layers[0].name == "rule"
    assert v.output["answer"] == "Paris"  # passthrough contract


def test_guard_partial_fail_collects_errors():
    guard = Guard.from_yaml(FIXTURE_DIR / "output_guard_minimal.yaml")
    v = guard.evaluate(
        {
            "answer": "",           # min_length violation
            "confidence": 1.5,      # le violation
            "category": "meme",     # enum violation
        }
    )
    assert v.passed is False
    rule_verdict = v.layers[0]
    assert not rule_verdict.passed
    got_types = {e.error_type for e in rule_verdict.errors}
    assert "min_length" in got_types
    assert "le" in got_types
    assert "enum" in got_types


def test_guard_missing_required_field():
    guard = Guard.from_yaml(FIXTURE_DIR / "output_guard_minimal.yaml")
    v = guard.evaluate({"answer": "x", "confidence": 0.5})  # category missing
    assert v.passed is False
    assert any(e.error_type == "required" for e in v.layers[0].errors)


# ---------------------------------------------------------------------------
# YAML loader · golden section warns (judge is now wired, golden still warns)
# ---------------------------------------------------------------------------

def test_yaml_warns_on_golden(tmp_path):
    yaml_text = """
layers:
  rule:
    schema:
      x: {type: str}
  golden:
    dataset: something.jsonl
"""
    p = tmp_path / "g.yaml"
    p.write_text(yaml_text, encoding="utf-8")
    with pytest.warns(UserWarning, match="golden"):
        guard = Guard.from_yaml(p)
    assert guard.evaluate({"x": "hi"}).passed
