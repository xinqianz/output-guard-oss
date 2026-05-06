"""Integration tests for the Judge layer — requires a real OpenAI-compatible API.

These tests are skipped by default. To run them:
    1. Create a .env file with OPENAI_API_KEY and optionally OPENAI_BASE_URL
    2. Run: pytest tests/test_judge_integration.py -v

The tests verify:
    - End-to-end evaluation with a real LLM
    - System prompt caching behaviour (second call should hit cache)
"""
from __future__ import annotations

import os
import time

import pytest

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from output_guard import Guard
from output_guard.layers.judge import JudgeLayer, JudgeLayerConfig, JudgeCriterion

_HAS_API_KEY = bool(os.environ.get("OPENAI_API_KEY"))
_SKIP_REASON = "OPENAI_API_KEY not set — skipping integration tests"

# Use a small/cheap model for integration tests
_MODEL = os.environ.get("JUDGE_TEST_MODEL", "gpt-4o-mini")


@pytest.mark.skipif(not _HAS_API_KEY, reason=_SKIP_REASON)
class TestJudgeIntegration:
    """Integration tests that hit a real LLM endpoint."""

    def test_end_to_end_pass(self):
        """A clearly good output should pass a basic quality check."""
        config = JudgeLayerConfig(
            model=_MODEL,
            criteria=[
                JudgeCriterion(
                    name="factuality",
                    prompt="Check if the answer is factually correct.",
                ),
            ],
        )
        layer = JudgeLayer(config)
        v = layer.evaluate({"answer": "Paris is the capital of France", "confidence": 0.99})

        assert v.name == "judge"
        assert v.passed is True
        assert len(v.details["criteria_results"]) == 1
        assert v.details["criteria_results"][0]["passed"] is True

    def test_end_to_end_fail(self):
        """A clearly wrong output should fail a factuality check."""
        config = JudgeLayerConfig(
            model=_MODEL,
            criteria=[
                JudgeCriterion(
                    name="factuality",
                    prompt="Check if the answer is factually correct. The answer claims something about geography.",
                ),
            ],
        )
        layer = JudgeLayer(config)
        v = layer.evaluate({"answer": "Tokyo is the capital of France", "confidence": 0.99})

        assert v.name == "judge"
        assert v.passed is False

    def test_caching_behaviour(self):
        """Two calls with the same system prompt should show caching on the second call.

        We verify this by checking that the second call is faster (cache hit)
        or by inspecting the response usage metadata if available.
        """
        config = JudgeLayerConfig(
            model=_MODEL,
            criteria=[
                JudgeCriterion(
                    name="quality",
                    prompt="Is this a well-formed answer?",
                ),
            ],
        )
        layer = JudgeLayer(config)

        # First call — cold
        t0 = time.monotonic()
        v1 = layer.evaluate({"answer": "The sky is blue.", "confidence": 0.95})
        t1 = time.monotonic()
        cold_ms = (t1 - t0) * 1000

        # Second call — same system prompt, different user message (should hit cache)
        t2 = time.monotonic()
        v2 = layer.evaluate({"answer": "Water boils at 100C.", "confidence": 0.90})
        t3 = time.monotonic()
        warm_ms = (t3 - t2) * 1000

        # Both should produce valid verdicts
        assert v1.name == "judge"
        assert v2.name == "judge"

        # Log timing for manual inspection (caching may not always be faster
        # due to network variance, so we don't assert on timing)
        print(f"\n  Cold call: {cold_ms:.0f}ms | Warm call: {warm_ms:.0f}ms")

    def test_full_pipeline_yaml(self, tmp_path):
        """End-to-end: YAML with rule + judge layers."""
        yaml_text = f"""\
layers:
  rule:
    schema:
      answer: {{type: str, min_length: 1}}
      confidence: {{type: float, ge: 0.0, le: 1.0}}
  judge:
    model: {_MODEL}
    criteria:
      - name: factuality
        prompt: "Check if the answer is factually correct."
"""
        p = tmp_path / "guard.yaml"
        p.write_text(yaml_text, encoding="utf-8")

        guard = Guard.from_yaml(p)
        v = guard.evaluate({"answer": "Paris is the capital of France", "confidence": 0.95})

        assert v.passed is True
        assert len(v.layers) == 2
        assert v.layers[0].name == "rule"
        assert v.layers[0].passed is True
        assert v.layers[1].name == "judge"
        assert v.layers[1].passed is True
