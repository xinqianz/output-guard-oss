"""Tests for the Judge layer · MVP (mock LLM, no real API calls)."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from output_guard import Guard
from output_guard.core.engine import EvaluationLayer
from output_guard.layers.judge import JudgeCriterion, JudgeLayer, JudgeLayerConfig
from output_guard.layers.rule import RuleLayer, RuleLayerConfig

FIXTURE_DIR = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _mock_response(content: str, finish_reason: str = "stop") -> Any:
    """Build a mock OpenAI ChatCompletion response."""
    message = SimpleNamespace(content=content)
    choice = SimpleNamespace(message=message, finish_reason=finish_reason)
    return SimpleNamespace(choices=[choice])


def _judge(
    criteria: list[dict[str, str]],
    model: str = "gpt-4o-mini",
    client: Any | None = None,
) -> JudgeLayer:
    config = JudgeLayerConfig(
        model=model,
        criteria=[JudgeCriterion(**c) for c in criteria],
    )
    return JudgeLayer(config, client=client)


# ---------------------------------------------------------------------------
# S2: Config validation
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# S2: Config validation
# ---------------------------------------------------------------------------


def test_config_valid():
    config = JudgeLayerConfig(
        model="gpt-4o-mini",
        criteria=[JudgeCriterion(name="test", prompt="Is this good?")],
    )
    assert config.model == "gpt-4o-mini"
    assert len(config.criteria) == 1


def test_config_missing_model():
    with pytest.raises(Exception):
        JudgeLayerConfig(criteria=[JudgeCriterion(name="t", prompt="p")])


def test_config_empty_criteria():
    with pytest.raises(Exception):
        JudgeLayerConfig(model="gpt-4o-mini", criteria=[])


def test_config_extra_field_rejected():
    with pytest.raises(Exception):
        JudgeLayerConfig(
            model="gpt-4o-mini",
            criteria=[JudgeCriterion(name="t", prompt="p")],
            temperature=0.5,  # not in schema
        )


def test_criterion_extra_field_rejected():
    with pytest.raises(Exception):
        JudgeCriterion(name="t", prompt="p", weight=1.0)


# ---------------------------------------------------------------------------
# S3: Prompt assembly
# ---------------------------------------------------------------------------


def test_prompt_system_message_is_fixed():
    """System prompt should be the same regardless of output content."""
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _mock_response(
        '{"passed": true, "reason": "ok"}'
    )

    layer = _judge([{"name": "c1", "prompt": "check it"}], client=mock_client)

    layer.evaluate({"answer": "A"})
    call1_messages = mock_client.chat.completions.create.call_args_list[0][1]["messages"]

    layer.evaluate({"answer": "B"})
    call2_messages = mock_client.chat.completions.create.call_args_list[1][1]["messages"]

    # System messages must be identical (caching-friendly)
    assert call1_messages[0] == call2_messages[0]
    assert call1_messages[0]["role"] == "system"

    # User messages must differ (contain different output)
    assert call1_messages[1] != call2_messages[1]
    assert '"A"' in call1_messages[1]["content"]
    assert '"B"' in call2_messages[1]["content"]


def test_prompt_user_message_contains_output_and_criterion():
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _mock_response(
        '{"passed": true, "reason": "ok"}'
    )

    layer = _judge(
        [{"name": "factuality", "prompt": "Is the answer factual?"}],
        client=mock_client,
    )
    layer.evaluate({"answer": "Paris is the capital of France"})

    user_msg = mock_client.chat.completions.create.call_args[1]["messages"][1]["content"]
    assert "Paris is the capital of France" in user_msg
    assert "factuality" in user_msg
    assert "Is the answer factual?" in user_msg


# ---------------------------------------------------------------------------
# S3: Response parsing — valid JSON
# ---------------------------------------------------------------------------


def test_response_pass():
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _mock_response(
        '{"passed": true, "reason": "Looks good"}'
    )

    layer = _judge([{"name": "c1", "prompt": "check"}], client=mock_client)
    v = layer.evaluate({"x": 1})

    assert v.passed is True
    assert v.name == "judge"
    assert v.details["criteria_results"][0]["passed"] is True
    assert v.details["criteria_results"][0]["reason"] == "Looks good"


def test_response_fail():
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _mock_response(
        '{"passed": false, "reason": "Contains hallucination"}'
    )

    layer = _judge([{"name": "c1", "prompt": "check"}], client=mock_client)
    v = layer.evaluate({"x": 1})

    assert v.passed is False
    assert "c1" in v.reason
    assert v.details["criteria_results"][0]["passed"] is False


# ---------------------------------------------------------------------------
# S3: Response parsing — malformed JSON
# ---------------------------------------------------------------------------


def test_response_malformed_json():
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _mock_response(
        "This is not JSON at all"
    )

    layer = _judge([{"name": "c1", "prompt": "check"}], client=mock_client)
    v = layer.evaluate({"x": 1})

    assert v.passed is False
    result = v.details["criteria_results"][0]
    assert result["error_type"] == "llm_parse_error"


def test_response_json_missing_passed_field():
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _mock_response(
        '{"result": true, "reason": "ok"}'
    )

    layer = _judge([{"name": "c1", "prompt": "check"}], client=mock_client)
    v = layer.evaluate({"x": 1})

    assert v.passed is False
    result = v.details["criteria_results"][0]
    assert result["error_type"] == "llm_parse_error"


# ---------------------------------------------------------------------------
# S3: API error handling
# ---------------------------------------------------------------------------


def test_api_error():
    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = ConnectionError("timeout")

    layer = _judge([{"name": "c1", "prompt": "check"}], client=mock_client)
    v = layer.evaluate({"x": 1})

    assert v.passed is False
    result = v.details["criteria_results"][0]
    assert result["error_type"] == "api_error"
    assert "timeout" in result["reason"]


# ---------------------------------------------------------------------------
# S3: LLM refusal (content filter)
# ---------------------------------------------------------------------------


def test_llm_refusal_content_filter():
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _mock_response(
        None, finish_reason="content_filter"
    )

    layer = _judge([{"name": "c1", "prompt": "check"}], client=mock_client)
    v = layer.evaluate({"x": 1})

    assert v.passed is False
    result = v.details["criteria_results"][0]
    assert result["error_type"] == "llm_refusal"


def test_llm_refusal_null_content():
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _mock_response(
        None, finish_reason="stop"
    )

    layer = _judge([{"name": "c1", "prompt": "check"}], client=mock_client)
    v = layer.evaluate({"x": 1})

    assert v.passed is False
    result = v.details["criteria_results"][0]
    assert result["error_type"] == "llm_refusal"


# ---------------------------------------------------------------------------
# S3: Multiple criteria
# ---------------------------------------------------------------------------


def test_multi_criteria_all_pass():
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _mock_response(
        '{"passed": true, "reason": "ok"}'
    )

    layer = _judge(
        [
            {"name": "c1", "prompt": "check 1"},
            {"name": "c2", "prompt": "check 2"},
        ],
        client=mock_client,
    )
    v = layer.evaluate({"x": 1})

    assert v.passed is True
    assert len(v.details["criteria_results"]) == 2
    assert mock_client.chat.completions.create.call_count == 2


def test_multi_criteria_partial_fail():
    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = [
        _mock_response('{"passed": true, "reason": "ok"}'),
        _mock_response('{"passed": false, "reason": "bad tone"}'),
    ]

    layer = _judge(
        [
            {"name": "factuality", "prompt": "check facts"},
            {"name": "tone", "prompt": "check tone"},
        ],
        client=mock_client,
    )
    v = layer.evaluate({"x": 1})

    assert v.passed is False
    assert "tone" in v.reason
    results = v.details["criteria_results"]
    assert results[0]["passed"] is True
    assert results[1]["passed"] is False


def test_multi_criteria_all_fail():
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _mock_response(
        '{"passed": false, "reason": "nope"}'
    )

    layer = _judge(
        [
            {"name": "c1", "prompt": "check 1"},
            {"name": "c2", "prompt": "check 2"},
        ],
        client=mock_client,
    )
    v = layer.evaluate({"x": 1})

    assert v.passed is False
    assert "c1" in v.reason and "c2" in v.reason


# ---------------------------------------------------------------------------
# S4: Engine integration — YAML with rule + judge
# ---------------------------------------------------------------------------


def test_guard_from_yaml_rule_and_judge(tmp_path):
    yaml_text = """\
layers:
  rule:
    schema:
      answer: {type: str, min_length: 1}
  judge:
    model: gpt-4o-mini
    criteria:
      - name: quality
        prompt: "Is the answer high quality?"
"""
    p = tmp_path / "g.yaml"
    p.write_text(yaml_text, encoding="utf-8")

    with patch("output_guard.layers.judge.JudgeLayer._get_client") as mock_get:
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _mock_response(
            '{"passed": true, "reason": "ok"}'
        )
        mock_get.return_value = mock_client

        guard = Guard.from_yaml(p)
        v = guard.evaluate({"answer": "Paris"})

    assert v.passed is True
    assert len(v.layers) == 2
    assert v.layers[0].name == "rule"
    assert v.layers[1].name == "judge"


def test_guard_rule_fail_skips_judge(tmp_path):
    yaml_text = """\
layers:
  rule:
    schema:
      answer: {type: str, min_length: 1}
  judge:
    model: gpt-4o-mini
    criteria:
      - name: quality
        prompt: "Is the answer high quality?"
"""
    p = tmp_path / "g.yaml"
    p.write_text(yaml_text, encoding="utf-8")

    with patch("output_guard.layers.judge.JudgeLayer._get_client") as mock_get:
        mock_client = MagicMock()
        mock_get.return_value = mock_client

        guard = Guard.from_yaml(p)
        v = guard.evaluate({"answer": ""})  # min_length fail

    assert v.passed is False
    assert v.layers[0].name == "rule"
    assert v.layers[0].passed is False
    assert v.layers[1].name == "judge"
    assert v.layers[1].skipped is True
    # Judge LLM should NOT have been called
    mock_client.chat.completions.create.assert_not_called()


# ---------------------------------------------------------------------------
# S1: Protocol compliance
# ---------------------------------------------------------------------------


def test_rule_layer_satisfies_protocol():
    assert isinstance(
        RuleLayer(RuleLayerConfig(schema={"x": {"type": "str"}})),
        EvaluationLayer,
    )


def test_judge_layer_satisfies_protocol():
    layer = _judge([{"name": "c1", "prompt": "check"}], client=MagicMock())
    assert isinstance(layer, EvaluationLayer)


# ---------------------------------------------------------------------------
# S4: YAML with judge-only (no rule)
# ---------------------------------------------------------------------------


def test_guard_judge_only(tmp_path):
    yaml_text = """\
layers:
  judge:
    model: gpt-4o-mini
    criteria:
      - name: quality
        prompt: "Is this good?"
"""
    p = tmp_path / "g.yaml"
    p.write_text(yaml_text, encoding="utf-8")

    with patch("output_guard.layers.judge.JudgeLayer._get_client") as mock_get:
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _mock_response(
            '{"passed": true, "reason": "ok"}'
        )
        mock_get.return_value = mock_client

        guard = Guard.from_yaml(p)
        v = guard.evaluate({"answer": "hello"})

    assert v.passed is True
    assert len(v.layers) == 1
    assert v.layers[0].name == "judge"


# ---------------------------------------------------------------------------
# S4: Golden still warns
# ---------------------------------------------------------------------------


def test_golden_still_warns(tmp_path):
    yaml_text = """\
layers:
  rule:
    schema:
      x: {type: str}
  golden:
    dataset: something.jsonl
"""
    p = tmp_path / "g.yaml"
    p.write_text(yaml_text, encoding="utf-8")
    with pytest.warns(UserWarning, match="golden"):
        Guard.from_yaml(p)
