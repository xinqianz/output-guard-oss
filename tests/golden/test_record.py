"""Record engine tests · JSONL append + hash stability + error modes."""
from __future__ import annotations

from pathlib import Path

import pytest

from output_guard import Guard, GoldenSet
from output_guard.golden.record import _hash_guard_yaml, _hash_input
from output_guard.golden.schema import GoldenEntry


def test_record_creates_jsonl_with_one_line(
    tmp_path: Path, rule_only_guard: Guard, rule_only_guard_yaml: Path, passing_output: dict
) -> None:
    jsonl = tmp_path / "regression.jsonl"
    gs = GoldenSet(jsonl)

    entry = gs.record(rule_only_guard, passing_output, guard_yaml_path=rule_only_guard_yaml)

    assert jsonl.exists()
    lines = jsonl.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    reloaded = GoldenEntry.model_validate_json(lines[0])
    assert reloaded == entry
    assert entry.snapshot.passed is True
    assert any(layer.name == "rule" and layer.passed for layer in entry.snapshot.layers)


def test_record_appends_not_dedups(
    tmp_path: Path, rule_only_guard: Guard, rule_only_guard_yaml: Path, passing_output: dict
) -> None:
    jsonl = tmp_path / "regression.jsonl"
    gs = GoldenSet(jsonl)
    gs.record(rule_only_guard, passing_output, guard_yaml_path=rule_only_guard_yaml)
    gs.record(rule_only_guard, passing_output, guard_yaml_path=rule_only_guard_yaml)
    lines = jsonl.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2  # same input → same id, but still append


def test_hash_input_stable_and_order_insensitive() -> None:
    a = {"answer": "x", "confidence": 0.5}
    b = {"confidence": 0.5, "answer": "x"}
    assert _hash_input(a) == _hash_input(b)
    assert _hash_input(a) != _hash_input({"answer": "y", "confidence": 0.5})


def test_hash_guard_yaml_changes_with_bytes(tmp_path: Path) -> None:
    p = tmp_path / "g.yaml"
    p.write_text("name: a\n", encoding="utf-8")
    sha1 = _hash_guard_yaml(p)
    p.write_text("name: b\n", encoding="utf-8")
    sha2 = _hash_guard_yaml(p)
    assert sha1 != sha2


def test_record_non_dict_output_raises_type_error(
    tmp_path: Path, rule_only_guard: Guard, rule_only_guard_yaml: Path
) -> None:
    gs = GoldenSet(tmp_path / "r.jsonl")
    with pytest.raises(TypeError):
        gs.record(rule_only_guard, "not a dict", guard_yaml_path=rule_only_guard_yaml)  # type: ignore[arg-type]
