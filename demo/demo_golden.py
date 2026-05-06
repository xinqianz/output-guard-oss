"""Self-contained demo for the Golden layer regression harness.

Run::

    python demo/demo_golden.py

The demo writes everything to a temporary directory (cleaned up at the
end), so it has no side effects on your working tree. It walks through:

1. Phase 1 · record three outputs against an initial output-guard.yaml.
2. Phase 2 · tighten output-guard.yaml (force a regression) and verify.
3. Phase 3 · loosen output-guard.yaml past the original (force an improvement)
   and verify.
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from textwrap import dedent

from output_guard import Guard, GoldenSet


def _write_guard(path: Path, *, min_length: int, le: float) -> None:
    path.write_text(
        dedent(
            f"""\
            name: demo-golden-guard
            layers:
              rule:
                schema:
                  answer:
                    type: str
                    min_length: {min_length}
                  confidence:
                    type: float
                    ge: 0.0
                    le: {le}
            """
        ),
        encoding="utf-8",
    )


def _print_report(label: str, report) -> None:  # noqa: ANN001 - demo brevity
    print(f"\n=== {label} ===")
    print(
        f"total={report.total} matched={report.matched} "
        f"regressions={len(report.regressions)} "
        f"improvements={len(report.improvements)} "
        f"drifts={len(report.drifts)}"
    )
    if report.config_drift:
        print(f"  ! config_drift: {report.config_drift_detail}")
    for diff in report.regressions:
        print(f"  [REGRESSION/{diff.category}] id={diff.id} :: {diff.summary}")
    for diff in report.improvements:
        print(f"  [IMPROVEMENT/{diff.category}] id={diff.id} :: {diff.summary}")
    for diff in report.drifts:
        print(f"  [DRIFT/{diff.category}] id={diff.id} :: {diff.summary}")


def main() -> None:
    workdir = Path(tempfile.mkdtemp(prefix="output-guard-demo-"))
    try:
        guard_yaml = workdir / "output-guard.yaml"
        jsonl = workdir / "regression.jsonl"

        # Phase 1 · permissive guard, record three outputs --------------
        _write_guard(guard_yaml, min_length=1, le=1.0)
        guard = Guard.from_yaml(guard_yaml)
        gs = GoldenSet(jsonl)

        outputs = [
            {"answer": "Paris", "confidence": 0.9},
            {"answer": "Rome", "confidence": 0.7},
            {"answer": "London", "confidence": 0.4},
        ]
        for out in outputs:
            entry = gs.record(guard, out, guard_yaml_path=guard_yaml)
            print(
                f"recorded id={entry.id} passed={entry.snapshot.passed} input={out}"
            )
        print(f"\n=== Phase 1: initial record done ({jsonl.name}, {len(outputs)} entries) ===")

        # Phase 2 · tighten output-guard.yaml so all three regress ------------
        _write_guard(guard_yaml, min_length=100, le=1.0)
        report = gs.verify(Guard.from_yaml(guard_yaml), guard_yaml_path=guard_yaml)
        _print_report("Phase 2: after tightening min_length to 100", report)

        # Phase 3 · loosen output-guard.yaml past the original ----------------
        _write_guard(guard_yaml, min_length=0, le=2.0)
        report = gs.verify(Guard.from_yaml(guard_yaml), guard_yaml_path=guard_yaml)
        _print_report("Phase 3: after loosening output-guard.yaml", report)

        print("\nGolden demo complete · cleaning up tempdir.")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    main()
