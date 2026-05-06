"""Schema round-trip + VerifyReport.has_regression."""
from __future__ import annotations

from output_guard.golden.schema import (
    DiffEntry,
    EntrySnapshot,
    GoldenEntry,
    LayerSnapshot,
    VerifyReport,
)


def test_layer_snapshot_error_types_default_empty() -> None:
    ls = LayerSnapshot(name="rule", passed=True)
    assert ls.error_types == []
    assert ls.skipped is False


def test_golden_entry_json_round_trip() -> None:
    entry = GoldenEntry(
        id="abc123",
        created_at="2026-05-05T00:00:00+00:00",
        guard_yaml_sha256="deadbeef",
        input={"answer": "x", "confidence": 0.5},
        snapshot=EntrySnapshot(
            passed=True,
            layers=[
                LayerSnapshot(
                    name="rule",
                    passed=True,
                    reason="ok",
                    error_types=[],
                )
            ],
        ),
    )
    raw = entry.model_dump_json()
    parsed = GoldenEntry.model_validate_json(raw)
    assert parsed == entry


def test_verify_report_has_regression() -> None:
    old = EntrySnapshot(passed=True, layers=[])
    new = EntrySnapshot(passed=False, layers=[])
    report = VerifyReport(
        total=1,
        matched=0,
        regressions=[
            DiffEntry(
                id="x",
                severity="regression",
                category="go_to_block",
                old=old,
                new=new,
                summary="flipped",
            )
        ],
    )
    assert report.has_regression() is True

    empty = VerifyReport(total=0, matched=0)
    assert empty.has_regression() is False
