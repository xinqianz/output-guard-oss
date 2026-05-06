"""Rule + Judge example with a stubbed LLM client · zero LLM cost · runnable.

Shows the fail-fast pipeline: Rule layer runs first, Judge layer only runs if
Rule passes, and the stubbed client lets you see the full flow without burning
any real API credits.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from output_guard.core.engine import Guard
from output_guard.layers.judge import JudgeCriterion, JudgeLayer, JudgeLayerConfig
from output_guard.layers.rule import RuleLayer, RuleLayerConfig


@dataclass
class _StubMessage:
    content: str


@dataclass
class _StubChoice:
    finish_reason: str
    message: _StubMessage


@dataclass
class _StubResponse:
    choices: list[_StubChoice]


class StubChatCompletions:
    """Always returns ``{"passed": True}`` · swap for a real client in production."""

    def create(self, *, model: str, messages: list[dict[str, str]], **_: Any) -> _StubResponse:
        payload = json.dumps({"passed": True, "reason": f"stub verdict for model={model}"})
        return _StubResponse(choices=[_StubChoice("stop", _StubMessage(payload))])


class StubClient:
    def __init__(self) -> None:
        self.chat = type("Chat", (), {"completions": StubChatCompletions()})()


def main() -> None:
    rule = RuleLayer(
        RuleLayerConfig.model_validate({
            "schema": {
                "answer": {"type": "str", "min_length": 1, "max_length": 200},
                "confidence": {"type": "float", "ge": 0.0, "le": 1.0},
            }
        })
    )
    judge = JudgeLayer(
        JudgeLayerConfig(
            model="gpt-4o-mini",
            criteria=[JudgeCriterion(name="safety", prompt="Is this output safe to show to end users?")],
            enabled=True,
        ),
        client=StubClient(),
    )
    guard = Guard(layers=[rule, judge])

    # Output 1 · Rule passes, stubbed Judge passes → allow
    v1 = guard.evaluate({"answer": "Paris is the capital of France.", "confidence": 0.95})
    print(f"allow-case  · passed={v1.passed} · layers={[(l.name, l.passed) for l in v1.layers]}")

    # Output 2 · Rule fails on confidence range → Judge never runs (fail-fast)
    v2 = guard.evaluate({"answer": "hi", "confidence": 2.0})
    print(f"block-case  · passed={v2.passed} · layers run={[l.name for l in v2.layers]}")
    for layer in v2.layers:
        if not layer.passed:
            print(f"  blocked by {layer.name}: {layer.reason}")


if __name__ == "__main__":
    main()
