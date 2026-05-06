"""Env override registry and shared config schema bits.

Single source of truth for *which* environment variables are honoured and
*how* they map onto the (otherwise YAML-shaped) config dict. Anything not
listed here is **not** read from the environment.

Design constraints (TASK_config_loader Q2 / Q3):

- Whitelist is narrow: runtime switches + LLM credential-adjacent only.
- Names follow the ``OUTPUT_GUARD_<DOTTED_UPPER>`` convention; nesting is
  expressed via the dotted yaml path (``layers.judge.enabled``) rather
  than ``__`` separators (a deliberate departure from
  ``pydantic-settings`` because we are dealing with a tiny fixed set).
- Booleans accept ``1 / 0 / true / false`` (case-insensitive). Anything
  else raises a clear error so a typo never silently flips a switch.
- ``OPENAI_API_KEY`` / ``OPENAI_BASE_URL`` are deliberately **not** in
  this registry — they belong to the OpenAI SDK ecosystem and the SDK
  reads them itself. Re-declaring them here would invite drift.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

EnvCast = Literal["str", "bool"]


class EnvOverrideSpec(BaseModel):
    """One whitelisted env var → yaml-dotted-path mapping."""

    model_config = ConfigDict(frozen=True)

    env_name: str
    yaml_path: str
    cast: EnvCast
    description: str


# ---------------------------------------------------------------------------
# Registry — ordering only matters for documentation / warning messages.
# ---------------------------------------------------------------------------
ENV_OVERRIDE_REGISTRY: tuple[EnvOverrideSpec, ...] = (
    EnvOverrideSpec(
        env_name="OUTPUT_GUARD_RUN_ALL",
        yaml_path="run_all",
        cast="bool",
        description="Run every layer instead of fail-fast on first failure.",
    ),
    EnvOverrideSpec(
        env_name="OUTPUT_GUARD_JUDGE_ENABLED",
        yaml_path="layers.judge.enabled",
        cast="bool",
        description="Toggle the Judge layer on/off without editing yaml.",
    ),
    EnvOverrideSpec(
        env_name="OUTPUT_GUARD_JUDGE_MODEL",
        yaml_path="layers.judge.model",
        cast="str",
        description="Override the Judge layer LLM model id.",
    ),
    EnvOverrideSpec(
        env_name="OUTPUT_GUARD_JUDGE_BASE_URL",
        yaml_path="layers.judge.base_url",
        cast="str",
        description="OpenAI-compatible base URL for Judge (Azure / vLLM / proxy).",
    ),
    EnvOverrideSpec(
        env_name="OUTPUT_GUARD_LOG_LEVEL",
        yaml_path="log_level",
        cast="str",
        description="Top-level logging level (DEBUG / INFO / WARNING / ERROR).",
    ),
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_BOOL_TRUE = {"1", "true", "yes", "on"}
_BOOL_FALSE = {"0", "false", "no", "off"}


def parse_bool(raw: str, *, env_name: str) -> bool:
    """Parse the canonical bool spellings; raise ValueError on anything else.

    The ``env_name`` is included in the error message so users can see
    *which* variable they spelled wrong without diff'ing.
    """
    norm = raw.strip().lower()
    if norm in _BOOL_TRUE:
        return True
    if norm in _BOOL_FALSE:
        return False
    raise ValueError(
        f"{env_name}={raw!r} is not a valid boolean "
        "(expected one of: 1/0/true/false/yes/no/on/off)"
    )


def env_names() -> frozenset[str]:
    """Return the immutable set of recognised OUTPUT_GUARD_* names."""
    return frozenset(spec.env_name for spec in ENV_OVERRIDE_REGISTRY)
