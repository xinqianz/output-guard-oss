"""Judge layer: LLM-as-judge semantic evaluation via OpenAI-compatible API.

This layer sends structured output + user-defined criteria to an LLM and
parses a pass/fail verdict from the response. The prompt structure is
caching-friendly: the system message is fixed per guard definition, while
the user message varies per evaluation call.

Failure modes:
    * ``llm_parse_error`` — LLM response is not valid JSON or missing fields
    * ``api_error``       — network / timeout / HTTP error from the API
    * ``llm_refusal``     — LLM refused to evaluate (content filter)
"""
from __future__ import annotations

import json
import logging
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from output_guard.core.verdict import LayerVerdict

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config models (consume the YAML ``layers.judge`` section)
# ---------------------------------------------------------------------------


class JudgeCriterion(BaseModel):
    """A single evaluation criterion for the Judge layer."""

    model_config = ConfigDict(extra="forbid")

    name: str
    prompt: str


class JudgeLayerConfig(BaseModel):
    """Top-level Judge layer config (the YAML ``layers.judge`` section)."""

    model_config = ConfigDict(extra="forbid")

    model: str
    criteria: list[JudgeCriterion] = Field(min_length=1)
    enabled: bool = True
    base_url: str | None = None


# ---------------------------------------------------------------------------
# System prompt (fixed per guard — caching-friendly)
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = """\
You are an evaluation judge. Your task is to assess whether a structured output \
meets a specific quality criterion.

You will receive:
1. A JSON object representing the output to evaluate.
2. A criterion describing what to check.

You MUST respond with ONLY a JSON object (no markdown, no explanation outside JSON):
{"passed": true/false, "reason": "one-line explanation"}

Rules:
- "passed": true means the output satisfies the criterion.
- "passed": false means it does not.
- "reason" must be a concise, single-line explanation (max 200 chars).
- Do NOT include any text outside the JSON object.
"""


# ---------------------------------------------------------------------------
# Judge layer
# ---------------------------------------------------------------------------


class JudgeLayer:
    """Evaluate structured outputs against semantic criteria via LLM.

    Each criterion is evaluated independently. The layer fails if any
    criterion fails (fail-fast within layer). All criteria results are
    collected in ``details.criteria_results``.
    """

    name = "judge"

    def __init__(
        self,
        config: JudgeLayerConfig,
        *,
        client: Any | None = None,
    ) -> None:
        self._config = config
        self._client = client

    def _get_client(self) -> Any:
        """Lazy-init the OpenAI client (deferred so import cost is paid only when needed)."""
        if self._client is not None:
            return self._client
        try:
            from openai import OpenAI

            kwargs: dict[str, Any] = {}
            if self._config.base_url is not None:
                kwargs["base_url"] = self._config.base_url
            self._client = OpenAI(**kwargs)
        except ImportError as exc:
            raise ImportError(
                "Judge layer requires the 'openai' package. "
                "Install it with: pip install 'output-guard[judge]'"
            ) from exc
        return self._client

    def evaluate(self, output: dict) -> LayerVerdict:
        """Evaluate output against all configured criteria."""
        criteria_results: list[dict[str, Any]] = []
        failed_criteria: list[str] = []

        for criterion in self._config.criteria:
            result = self._evaluate_criterion(criterion, output)
            criteria_results.append(result)
            if not result["passed"]:
                failed_criteria.append(criterion.name)

        details: dict[str, Any] = {"criteria_results": criteria_results}

        if failed_criteria:
            return LayerVerdict(
                name="judge",
                passed=False,
                reason=f"failed criteria: {', '.join(failed_criteria)}",
                details=details,
            )
        return LayerVerdict(
            name="judge",
            passed=True,
            reason="all criteria passed",
            details=details,
        )

    def _evaluate_criterion(
        self,
        criterion: JudgeCriterion,
        output: dict,
    ) -> dict[str, Any]:
        """Call LLM for a single criterion and parse the response."""
        user_message = (
            f"## Output to evaluate\n"
            f"```json\n{json.dumps(output, ensure_ascii=False, default=str)}\n```\n\n"
            f"## Criterion: {criterion.name}\n"
            f"{criterion.prompt}"
        )

        try:
            client = self._get_client()
            response = client.chat.completions.create(
                model=self._config.model,
                messages=[
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": user_message},
                ],
                temperature=0.0,
            )
        except ImportError:
            raise
        except Exception as exc:
            logger.warning("Judge API call failed for criterion %r: %s", criterion.name, exc)
            return {
                "criterion": criterion.name,
                "passed": False,
                "reason": f"API error: {exc}",
                "error_type": "api_error",
            }

        # Extract response content
        choice = response.choices[0]

        # Check for content filter / refusal
        if choice.finish_reason == "content_filter" or choice.message.content is None:
            return {
                "criterion": criterion.name,
                "passed": False,
                "reason": "LLM refused to evaluate (content filter)",
                "error_type": "llm_refusal",
            }

        raw_content = choice.message.content.strip()

        # Parse JSON response
        try:
            parsed = json.loads(raw_content)
            if not isinstance(parsed, dict) or "passed" not in parsed:
                raise ValueError("Missing 'passed' field in response")
            return {
                "criterion": criterion.name,
                "passed": bool(parsed["passed"]),
                "reason": str(parsed.get("reason", "")),
                "raw_response": raw_content,
            }
        except (json.JSONDecodeError, ValueError, KeyError) as exc:
            logger.warning(
                "Judge response parse failed for criterion %r: %s (raw: %s)",
                criterion.name,
                exc,
                raw_content[:200],
            )
            return {
                "criterion": criterion.name,
                "passed": False,
                "reason": f"LLM response parse error: {exc}",
                "error_type": "llm_parse_error",
                "raw_response": raw_content,
            }
