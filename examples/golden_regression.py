"""Golden layer regression harness example · zero LLM cost · runnable.

Record two verdicts against a permissive guard, then tighten the guard and
re-verify to surface the resulting regressions.
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from textwrap import dedent

from output_guard import Guard, GoldenSet


def _write_guard(path: Path, *, min_length: int) -> None:
    path.write_text(
        dedent(f"""
            name: demo-golden-guard
            layers:
              rule:
                schema:
                  answer:
                    type: str
                    min_length: {min_length}
        """).strip(),
        encoding="utf-8",
    )


def main() -> None:
    workdir = Path(tempfile.mkdtemp(prefix="output-guard-example-"))
    try:
        guard_yaml = workdir / "output-guard.yaml"
        jsonl = workdir / "regression.jsonl"

        # Phase 1 · record two outputs against a permissive guard
        _write_guard(guard_yaml, min_length=1)
        gs = GoldenSet(jsonl)
        for out in [{"answer": "Paris"}, {"answer": "Rome"}]:
            entry = gs.record(Guard.from_yaml(guard_yaml), out, guard_yaml_path=guard_yaml)
            print(f"recorded id={entry.id} passed={entry.snapshot.passed}")

        # Phase 2 · tighten min_length · replay · expect two regressions
        _write_guard(guard_yaml, min_length=100)
        report = gs.verify(Guard.from_yaml(guard_yaml), guard_yaml_path=guard_yaml)
        print(f"\nverify · total={report.total} regressions={len(report.regressions)}")
        for diff in report.regressions:
            print(f"  [REGRESSION/{diff.category}] id={diff.id} :: {diff.summary}")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    main()
