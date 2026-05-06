"""Golden layer record engine · run Guard + append a JSONL line."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from output_guard.core.verdict import GuardVerdict, LayerVerdict
from output_guard.golden.schema import (
    EntrySnapshot,
    GoldenEntry,
    LayerSnapshot,
    VerifyReport,
)

if TYPE_CHECKING:
    from output_guard.core.engine import Guard


# ---------------------------------------------------------------------------
# Hashing helpers
# ---------------------------------------------------------------------------


def _canonical_json(obj: dict) -> str:
    """Deterministic JSON for hashing: sorted keys, no whitespace, UTF-8."""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _hash_input(output: dict) -> str:
    """Short stable id for a record entry (first 12 hex chars of sha256)."""
    blob = _canonical_json(output).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:12]


def _hash_guard_yaml(path: str | Path) -> str:
    """sha256 of the output-guard.yaml file bytes (hex digest).

    Raises:
        FileNotFoundError: if the output-guard.yaml file does not exist.
    """
    data = Path(path).read_bytes()
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Verdict → snapshot projection
# ---------------------------------------------------------------------------


def _project_layer(verdict: LayerVerdict) -> LayerSnapshot:
    """Project a full LayerVerdict into the JSONL-stable LayerSnapshot.

    Only ``error_type`` tags are kept from ``errors`` — ``field`` /
    ``message`` / ``actual_value`` would make diffs brittle against
    natural phrasing / dynamic content drift.
    """
    error_types = sorted(err.error_type for err in verdict.errors)
    return LayerSnapshot(
        name=verdict.name,
        passed=verdict.passed,
        skipped=verdict.skipped,
        reason=verdict.reason,
        error_types=error_types,
    )


def _project_verdict(verdict: GuardVerdict) -> EntrySnapshot:
    return EntrySnapshot(
        passed=verdict.passed,
        layers=[_project_layer(lv) for lv in verdict.layers],
    )


# ---------------------------------------------------------------------------
# GoldenSet — public API
# ---------------------------------------------------------------------------


class GoldenSet:
    """Read / write / verify a JSONL regression set.

    Typical usage::

        from output_guard import Guard, GoldenSet

        guard = Guard.from_yaml("output-guard.yaml")
        gs = GoldenSet("regression.jsonl")
        gs.record(guard, output={"answer": "...", "confidence": 0.9},
                  guard_yaml_path="output-guard.yaml")

        # ... time passes, output-guard.yaml or layer code evolves ...

        report = gs.verify(guard, guard_yaml_path="output-guard.yaml")
        assert not report.has_regression()

    Notes on Judge layer LLM noise:
        LLM calls are non-deterministic by default. If your output-guard.yaml
        uses the Judge layer, prefer ``temperature=0`` at record time and
        treat ``drift`` entries on judge-layer ``error_types`` as
        information, not as failures. MVP does not fix LLM responses
        (no VCR/cassette); see :doc:`docs/golden.md` for guidance.
    """

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    # ------------------------------------------------------------------
    # Record
    # ------------------------------------------------------------------
    def record(
        self,
        guard: "Guard",
        output: dict,
        *,
        guard_yaml_path: str | Path,
    ) -> GoldenEntry:
        """Run ``guard`` on ``output`` and append one line to the JSONL.

        The verdict is computed with ``run_all=False`` (the Guard default);
        the Golden layer intentionally does not expose a ``run_all`` flag
        because snapshot semantics == "what Guard would actually return to
        a user at record time".
        """
        if not isinstance(output, dict):
            raise TypeError(
                f"GoldenSet.record expects a dict output, got {type(output).__name__}"
            )

        guard_sha = _hash_guard_yaml(guard_yaml_path)
        verdict = guard.evaluate(output, run_all=False)
        snapshot = _project_verdict(verdict)

        entry = GoldenEntry(
            id=_hash_input(output),
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            guard_yaml_sha256=guard_sha,
            input=output,
            snapshot=snapshot,
        )

        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as fh:
            fh.write(entry.model_dump_json())
            fh.write("\n")

        return entry

    # ------------------------------------------------------------------
    # Load
    # ------------------------------------------------------------------
    def load(self) -> list[GoldenEntry]:
        """Parse every JSONL line. Missing file → empty list.

        Raises:
            ValueError: if any line is not valid JSON / schema. The error
                message includes the 1-indexed line number.
        """
        if not self._path.exists():
            return []
        entries: list[GoldenEntry] = []
        with self._path.open("r", encoding="utf-8") as fh:
            for lineno, raw in enumerate(fh, start=1):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    entries.append(GoldenEntry.model_validate_json(raw))
                except Exception as exc:  # noqa: BLE001 - rewrap w/ lineno
                    raise ValueError(
                        f"{self._path}:{lineno}: invalid GoldenEntry line: {exc}"
                    ) from exc
        return entries

    # ------------------------------------------------------------------
    # Verify (delegate)
    # ------------------------------------------------------------------
    def verify(
        self,
        guard: "Guard",
        *,
        guard_yaml_path: str | Path,
    ) -> VerifyReport:
        """Re-run every stored entry and diff against the recorded snapshot.

        See :mod:`output_guard.golden.verify` for the diff policy.
        """
        # Local import avoids a circular import at package init time.
        from output_guard.golden.verify import run_verify

        return run_verify(self.load(), guard, guard_yaml_path=guard_yaml_path)
