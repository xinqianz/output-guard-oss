"""Shared fixtures for Golden layer tests · keep guard.yaml rule-only."""
from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from output_guard import Guard


@pytest.fixture
def rule_only_guard_yaml(tmp_path: Path) -> Path:
    """A minimal rule-only guard.yaml with two fields.

    ``answer`` is a non-empty string; ``confidence`` is a float in [0, 1].
    Verify tests mutate this file in place to trigger diff categories.
    """
    yaml_path = tmp_path / "guard.yaml"
    yaml_path.write_text(
        dedent(
            """\
            name: golden-test-guard
            layers:
              rule:
                schema:
                  answer:
                    type: str
                    min_length: 1
                  confidence:
                    type: float
                    ge: 0.0
                    le: 1.0
            """
        ),
        encoding="utf-8",
    )
    return yaml_path


@pytest.fixture
def rule_only_guard(rule_only_guard_yaml: Path) -> Guard:
    return Guard.from_yaml(rule_only_guard_yaml)


@pytest.fixture
def passing_output() -> dict:
    return {"answer": "hello", "confidence": 0.9}


@pytest.fixture
def failing_output() -> dict:
    # answer empty → min_length violation
    return {"answer": "", "confidence": 0.5}
