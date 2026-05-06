"""Rule-only example · zero LLM cost · runnable.

Defines a small guard with three fields, then runs two outputs through it: one
that passes every constraint and one that violates several at once.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from textwrap import dedent

from output_guard import Guard


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        guard_yaml = Path(tmp) / "output-guard.yaml"
        guard_yaml.write_text(dedent("""
            name: qa-output-guard
            layers:
              rule:
                schema:
                  answer:
                    type: str
                    min_length: 1
                    max_length: 200
                  confidence:
                    type: float
                    ge: 0.0
                    le: 1.0
                  sources:
                    type: list
                    min_length: 1
        """).strip(), encoding="utf-8")

        guard = Guard.from_yaml(str(guard_yaml))

        good = guard.evaluate({"answer": "Paris", "confidence": 0.92, "sources": ["wikipedia"]})
        print(f"good output · passed={good.passed} · layers={[(l.name, l.passed) for l in good.layers]}")

        bad = guard.evaluate({"answer": "", "confidence": 2.0, "sources": []})
        print(f"bad output  · passed={bad.passed}")
        for layer in bad.layers:
            if not layer.passed:
                print(f"  blocked by {layer.name}: {layer.reason}")


if __name__ == "__main__":
    main()
