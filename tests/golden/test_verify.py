"""Verify engine tests · one test per diff category + config drift + edge cases."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from textwrap import dedent

import pytest

from output_guard import Guard, GoldenSet
from output_guard.golden.record import _hash_guard_yaml
from output_guard.golden.schema import (
    EntrySnapshot,
    GoldenEntry,
    LayerSnapshot,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _write_guard(path: Path, *, min_length: int = 1) -> None:
    path.write_text(
        dedent(
            f"""\
            name: verify-test-guard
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


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_verify_full_match_on_unchanged_guard(tmp_path: Path) -> None:
    yaml_path = tmp_path / "guard.yaml"
    _write_guard(yaml_path, min_length=1)
    guard = Guard.from_yaml(yaml_path)
    gs = GoldenSet(tmp_path / "r.jsonl")
    gs.record(guard, {"answer": "ok", "confidence": 0.5}, guard_yaml_path=yaml_path)
    gs.record(guard, {"answer": "also ok", "confidence": 0.9}, guard_yaml_path=yaml_path)

    report = gs.verify(guard, guard_yaml_path=yaml_path)

    assert report.total == 2
    assert report.matched == 2
    assert report.regressions == []
    assert report.improvements == []
    assert report.drifts == []
    assert report.config_drift is False


def test_verify_regression_go_to_block(tmp_path: Path) -> None:
    yaml_path = tmp_path / "guard.yaml"
    _write_guard(yaml_path, min_length=1)
    gs = GoldenSet(tmp_path / "r.jsonl")
    gs.record(
        Guard.from_yaml(yaml_path),
        {"answer": "hi", "confidence": 0.5},
        guard_yaml_path=yaml_path,
    )

    # Tighten guard.yaml so the recorded output now fails
    _write_guard(yaml_path, min_length=100)
    report = gs.verify(Guard.from_yaml(yaml_path), guard_yaml_path=yaml_path)

    assert report.has_regression() is True
    assert len(report.regressions) == 1
    assert report.regressions[0].category == "go_to_block"
    assert report.regressions[0].severity == "regression"
    assert "True→False" in report.regressions[0].summary
    # Config sha changed → drift warning also fires (non-fatal)
    assert report.config_drift is True


def test_verify_improvement_block_to_go(tmp_path: Path) -> None:
    yaml_path = tmp_path / "guard.yaml"
    _write_guard(yaml_path, min_length=100)
    gs = GoldenSet(tmp_path / "r.jsonl")
    gs.record(
        Guard.from_yaml(yaml_path),
        {"answer": "hi", "confidence": 0.5},
        guard_yaml_path=yaml_path,
    )

    # Relax guard.yaml so the recorded output now passes
    _write_guard(yaml_path, min_length=1)
    report = gs.verify(Guard.from_yaml(yaml_path), guard_yaml_path=yaml_path)

    assert report.has_regression() is False
    assert len(report.improvements) == 1
    assert report.improvements[0].category == "block_to_go"
    assert report.improvements[0].severity == "improvement"


def _make_hand_entry(
    jsonl: Path,
    *,
    input_dict: dict,
    old_snapshot: EntrySnapshot,
    guard_yaml_sha: str,
) -> None:
    """Write a single crafted JSONL entry to simulate old snapshots."""
    entry = GoldenEntry(
        id="handcrafted",
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        guard_yaml_sha256=guard_yaml_sha,
        input=input_dict,
        snapshot=old_snapshot,
    )
    jsonl.write_text(entry.model_dump_json() + "\n", encoding="utf-8")


def test_verify_drift_layer_passed_changed(tmp_path: Path) -> None:
    """Hand-craft a snapshot that claims a second layer existed and passed;
    current guard has only one layer. Aggregate passed stays True, but the
    layer pass-set differs → drift (layer_passed_changed)."""
    yaml_path = tmp_path / "guard.yaml"
    _write_guard(yaml_path, min_length=1)
    guard = Guard.from_yaml(yaml_path)

    jsonl = tmp_path / "r.jsonl"
    old = EntrySnapshot(
        passed=True,
        layers=[
            LayerSnapshot(name="rule", passed=True, reason="ok", error_types=[]),
            # A synthetic judge layer that "existed" at record time
            LayerSnapshot(name="judge", passed=True, reason="ok", error_types=[]),
        ],
    )
    _make_hand_entry(
        jsonl,
        input_dict={"answer": "hi", "confidence": 0.5},
        old_snapshot=old,
        guard_yaml_sha=_hash_guard_yaml(yaml_path),
    )

    report = GoldenSet(jsonl).verify(guard, guard_yaml_path=yaml_path)
    assert report.regressions == []
    assert report.improvements == []
    assert len(report.drifts) == 1
    assert report.drifts[0].category == "layer_passed_changed"
    assert "judge" in report.drifts[0].summary


def test_verify_drift_error_set_changed(tmp_path: Path) -> None:
    """Hand-craft an old snapshot whose rule layer failed with a different
    error set than what we'd produce now — aggregate + per-layer passed
    match (both False), but the error_types set differs → drift
    (error_set_changed)."""
    yaml_path = tmp_path / "guard.yaml"
    _write_guard(yaml_path, min_length=1)
    guard = Guard.from_yaml(yaml_path)

    jsonl = tmp_path / "r.jsonl"
    # Current run on this input: confidence out of range → ge error
    # Old snapshot: claim regex error type instead (synthetic, for diff)
    old = EntrySnapshot(
        passed=False,
        layers=[
            LayerSnapshot(
                name="rule",
                passed=False,
                reason="old",
                error_types=["regex"],
            ),
        ],
    )
    _make_hand_entry(
        jsonl,
        input_dict={"answer": "hi", "confidence": 99.0},  # violates le: 1.0 → le tag
        old_snapshot=old,
        guard_yaml_sha=_hash_guard_yaml(yaml_path),
    )

    report = GoldenSet(jsonl).verify(guard, guard_yaml_path=yaml_path)
    assert report.regressions == []
    assert report.improvements == []
    assert len(report.drifts) == 1
    assert report.drifts[0].category == "error_set_changed"
    summary = report.drifts[0].summary
    assert "rule" in summary
    # set diff format: +[...] -[...] · regex removed, le added
    assert "+['le']" in summary
    assert "-['regex']" in summary


def test_verify_config_drift_is_warning_not_failure(tmp_path: Path) -> None:
    yaml_path = tmp_path / "guard.yaml"
    _write_guard(yaml_path, min_length=1)
    gs = GoldenSet(tmp_path / "r.jsonl")
    gs.record(
        Guard.from_yaml(yaml_path),
        {"answer": "hi", "confidence": 0.5},
        guard_yaml_path=yaml_path,
    )
    # Append a whitespace byte to change sha but keep semantics
    with yaml_path.open("a", encoding="utf-8") as fh:
        fh.write("# comment\n")

    report = gs.verify(Guard.from_yaml(yaml_path), guard_yaml_path=yaml_path)
    assert report.config_drift is True
    assert "1/1" in report.config_drift_detail
    # Semantics unchanged → still a match, not a regression
    assert report.matched == 1
    assert report.has_regression() is False


def test_verify_empty_jsonl(tmp_path: Path) -> None:
    yaml_path = tmp_path / "guard.yaml"
    _write_guard(yaml_path, min_length=1)
    jsonl = tmp_path / "r.jsonl"
    jsonl.write_text("", encoding="utf-8")

    report = GoldenSet(jsonl).verify(Guard.from_yaml(yaml_path), guard_yaml_path=yaml_path)
    assert report.total == 0
    assert report.matched == 0
    assert report.has_regression() is False


def test_verify_malformed_line_raises_value_error_with_lineno(tmp_path: Path) -> None:
    yaml_path = tmp_path / "guard.yaml"
    _write_guard(yaml_path, min_length=1)
    jsonl = tmp_path / "r.jsonl"
    # Valid line then a broken one
    good = GoldenEntry(
        id="ok",
        created_at="2026-05-05T00:00:00+00:00",
        guard_yaml_sha256=_hash_guard_yaml(yaml_path),
        input={"answer": "hi", "confidence": 0.5},
        snapshot=EntrySnapshot(passed=True, layers=[]),
    ).model_dump_json()
    jsonl.write_text(good + "\n{not valid json}\n", encoding="utf-8")

    with pytest.raises(ValueError, match=":2:"):
        GoldenSet(jsonl).verify(Guard.from_yaml(yaml_path), guard_yaml_path=yaml_path)
