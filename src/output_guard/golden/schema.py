"""Golden layer data models.

The Golden layer persists one ``GoldenEntry`` per JSONL line and produces a
``VerifyReport`` when re-running the recorded set against a (possibly
evolved) ``Guard``. The ``LayerSnapshot`` projection intentionally drops
``details`` (e.g. Judge layer raw LLM response) because those values are
large and non-deterministic; diffing only on ``passed`` and the
``error_types`` *set* keeps verify signals meaningful.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from output_guard.core.verdict import LayerName

# ---------------------------------------------------------------------------
# Snapshot projection (what we persist into JSONL per layer)
# ---------------------------------------------------------------------------


class LayerSnapshot(BaseModel):
    """Stable projection of one :class:`LayerVerdict` into JSONL.

    Field contract:

    - ``name``         : layer identifier (``rule`` / ``judge`` / ``golden``)
    - ``passed``       : did the layer pass
    - ``skipped``      : was the layer skipped (e.g. fail-fast cut)
    - ``reason``       : free-form human summary; stored but not diffed
    - ``error_types``  : sorted list of ``RuleError.error_type`` tags; only
                         the *set* value participates in diffing — order is
                         irrelevant, ``field`` / ``message`` / ``actual_value``
                         are intentionally dropped.
    """

    model_config = ConfigDict(frozen=True)

    name: LayerName
    passed: bool
    skipped: bool = False
    reason: str = ""
    error_types: list[str] = Field(default_factory=list)


class EntrySnapshot(BaseModel):
    """Stable projection of a :class:`GuardVerdict` into JSONL."""

    model_config = ConfigDict(frozen=True)

    passed: bool
    layers: list[LayerSnapshot] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# JSONL line model
# ---------------------------------------------------------------------------


class GoldenEntry(BaseModel):
    """One line of the Golden JSONL regression set.

    ``id`` is a short content hash over the canonicalised ``input`` (see
    :func:`output_guard.golden.record._hash_input`). The same input produces
    the same id across processes, but entries are *not* deduplicated —
    ``record`` always appends (MVP contract).
    """

    model_config = ConfigDict(frozen=True)

    id: str
    created_at: str  # ISO-8601, generated at record time
    guard_yaml_sha256: str
    input: dict
    snapshot: EntrySnapshot


# ---------------------------------------------------------------------------
# Verify report
# ---------------------------------------------------------------------------

Severity = Literal["regression", "improvement", "drift"]
DiffCategory = Literal[
    "go_to_block",
    "block_to_go",
    "layer_passed_changed",
    "error_set_changed",
]


class DiffEntry(BaseModel):
    """A single verdict delta produced by :meth:`GoldenSet.verify`.

    At most one ``DiffEntry`` is produced per input entry; categories are
    evaluated in priority order (see :func:`_diff`) and the first match
    wins. If nothing differs the entry contributes to ``matched`` instead.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    severity: Severity
    category: DiffCategory
    old: EntrySnapshot
    new: EntrySnapshot
    summary: str


class VerifyReport(BaseModel):
    """Aggregate report returned by :meth:`GoldenSet.verify`.

    ``config_drift`` surfaces when any entry was recorded against a
    different ``output-guard.yaml`` sha256 than the one currently on disk. It is
    a *warning*, not a failure: "I changed output-guard.yaml" is precisely the
    main motivation for running verify, so blocking on hash mismatch
    would defeat the tool.
    """

    total: int = 0
    matched: int = 0
    regressions: list[DiffEntry] = Field(default_factory=list)
    improvements: list[DiffEntry] = Field(default_factory=list)
    drifts: list[DiffEntry] = Field(default_factory=list)
    config_drift: bool = False
    config_drift_detail: str = ""

    def has_regression(self) -> bool:
        """True iff at least one entry flipped GO → BLOCK."""
        return len(self.regressions) > 0
