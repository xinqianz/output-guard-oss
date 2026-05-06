"""Golden layer verify engine · replay + diff policy.

Diff policy (priority order — first hit wins, one DiffEntry per entry):

    1. regression       : old.passed=True  AND new.passed=False
                          → category=go_to_block
    2. improvement      : old.passed=False AND new.passed=True
                          → category=block_to_go
    3. drift (layer)    : aggregate passed unchanged, but some layer
                          changed its passed value (incl. layers
                          added/removed between old and new snapshot)
                          → category=layer_passed_changed
    4. drift (errors)   : every layer's passed matches, but at least one
                          layer's set(error_types) changed
                          → category=error_set_changed
    5. match            : none of the above → no DiffEntry emitted

Intentionally *not* considered: ``reason`` string changes, ``skipped``
ordering, and anything in the dropped ``details`` payload. Those signals
are too noisy to act on.
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from output_guard.golden.record import _hash_guard_yaml, _project_verdict
from output_guard.golden.schema import (
    DiffEntry,
    EntrySnapshot,
    GoldenEntry,
    LayerSnapshot,
    VerifyReport,
)

if TYPE_CHECKING:
    from output_guard.core.engine import Guard


# ---------------------------------------------------------------------------
# Diff helpers
# ---------------------------------------------------------------------------


def _layers_by_name(snapshot: EntrySnapshot) -> dict[str, LayerSnapshot]:
    """Index a snapshot's layers by ``name``. Later entries win on collision.

    Guard.evaluate never emits duplicate layer names in practice, but
    defending against it keeps the diff total even if someone hand-edits
    a JSONL line.
    """
    return {layer.name: layer for layer in snapshot.layers}


def _passed_by_layer(layers: dict[str, LayerSnapshot]) -> dict[str, bool]:
    return {name: ls.passed for name, ls in layers.items()}


def _error_sets_by_layer(layers: dict[str, LayerSnapshot]) -> dict[str, frozenset[str]]:
    return {name: frozenset(ls.error_types) for name, ls in layers.items()}


def _format_set_diff(old_set: frozenset[str], new_set: frozenset[str]) -> str:
    added = sorted(new_set - old_set)
    removed = sorted(old_set - new_set)
    return f"+{added} -{removed}"


def _summarize_layer_passed_change(
    old_layers: dict[str, LayerSnapshot],
    new_layers: dict[str, LayerSnapshot],
) -> str:
    parts: list[str] = []
    all_names = sorted(set(old_layers) | set(new_layers))
    for name in all_names:
        old = old_layers.get(name)
        new = new_layers.get(name)
        if old is None:
            parts.append(f"{name}: added (passed={new.passed})")
        elif new is None:
            parts.append(f"{name}: removed (was passed={old.passed})")
        elif old.passed != new.passed:
            parts.append(f"{name}: passed {old.passed}→{new.passed}")
    return " · ".join(parts) if parts else "layer set changed"


def _summarize_error_set_change(
    old_layers: dict[str, LayerSnapshot],
    new_layers: dict[str, LayerSnapshot],
) -> str:
    parts: list[str] = []
    for name in sorted(set(old_layers) | set(new_layers)):
        old_set = frozenset(old_layers[name].error_types) if name in old_layers else frozenset()
        new_set = frozenset(new_layers[name].error_types) if name in new_layers else frozenset()
        if old_set != new_set:
            parts.append(f"{name}: errors {_format_set_diff(old_set, new_set)}")
    return " · ".join(parts) if parts else "error sets changed"


def _diff(
    *,
    entry_id: str,
    old: EntrySnapshot,
    new: EntrySnapshot,
) -> DiffEntry | None:
    """Compute at most one DiffEntry between two snapshots.

    See module docstring for the priority ladder.
    """
    old_layers = _layers_by_name(old)
    new_layers = _layers_by_name(new)

    # Priority 1 & 2 — aggregate verdict flipped
    if old.passed and not new.passed:
        return DiffEntry(
            id=entry_id,
            severity="regression",
            category="go_to_block",
            old=old,
            new=new,
            summary=(
                "aggregate passed True→False · "
                + _summarize_layer_passed_change(old_layers, new_layers)
            ),
        )
    if not old.passed and new.passed:
        return DiffEntry(
            id=entry_id,
            severity="improvement",
            category="block_to_go",
            old=old,
            new=new,
            summary=(
                "aggregate passed False→True · "
                + _summarize_layer_passed_change(old_layers, new_layers)
            ),
        )

    # Priority 3 — aggregate unchanged, but some layer's passed changed
    # (including a layer appearing or disappearing in the pipeline)
    if _passed_by_layer(old_layers) != _passed_by_layer(new_layers):
        return DiffEntry(
            id=entry_id,
            severity="drift",
            category="layer_passed_changed",
            old=old,
            new=new,
            summary=_summarize_layer_passed_change(old_layers, new_layers),
        )

    # Priority 4 — every passed matches, but some error_types set changed
    if _error_sets_by_layer(old_layers) != _error_sets_by_layer(new_layers):
        return DiffEntry(
            id=entry_id,
            severity="drift",
            category="error_set_changed",
            old=old,
            new=new,
            summary=_summarize_error_set_change(old_layers, new_layers),
        )

    # Match — no diff
    return None


# ---------------------------------------------------------------------------
# Top-level runner
# ---------------------------------------------------------------------------


def run_verify(
    entries: list[GoldenEntry],
    guard: "Guard",
    *,
    guard_yaml_path: str | Path,
) -> VerifyReport:
    """Replay every entry against ``guard`` and aggregate a VerifyReport."""
    report = VerifyReport(total=len(entries))

    current_sha = _hash_guard_yaml(guard_yaml_path)
    drifted_count = sum(1 for e in entries if e.guard_yaml_sha256 != current_sha)
    if drifted_count:
        report.config_drift = True
        report.config_drift_detail = (
            f"{drifted_count}/{len(entries)} entries recorded against a different "
            f"output-guard.yaml (current sha256={current_sha[:12]}...); treating as warning."
        )

    for entry in entries:
        new_verdict = guard.evaluate(entry.input, run_all=False)
        new_snapshot = _project_verdict(new_verdict)
        diff = _diff(entry_id=entry.id, old=entry.snapshot, new=new_snapshot)
        if diff is None:
            report.matched += 1
            continue
        if diff.severity == "regression":
            report.regressions.append(diff)
        elif diff.severity == "improvement":
            report.improvements.append(diff)
        else:
            report.drifts.append(diff)

    return report
