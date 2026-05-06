"""Verdict data models shared across all evaluation layers.

These models form the stable public surface for reporting layer outcomes.
They are defined here (not in ``layers/``) because Rule / Judge / Golden all
return ``LayerVerdict``, and ``GuardVerdict`` aggregates them.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

LayerName = Literal["rule", "judge", "golden"]


class RuleError(BaseModel):
    """A single structural / constraint violation produced by the Rule layer.

    ``field`` is a dot-path (e.g. ``"payload.confidence"``) locating the
    offending field in the input. ``error_type`` is a short machine-readable
    tag (``"type_error"`` / ``"min_length"`` / ``"enum"`` / ...). Down-stream
    error formatters can render this without touching pydantic internals.
    """

    model_config = ConfigDict(frozen=True)

    field: str
    error_type: str
    message: str
    actual_value: Any = None


class LayerVerdict(BaseModel):
    """Outcome of a single evaluation layer.

    Field contract (stable · referenced by README § API Overview):

    - ``name``    : which layer produced this verdict
    - ``passed``  : did the output satisfy this layer
    - ``reason``  : human-readable summary (one line)
    - ``skipped`` : layer was not executed (e.g. fail-fast cut)
    - ``errors``  : structured error list (Rule layer; empty for others)
    - ``details`` : layer-specific payload (e.g. LLM raw response for Judge)
    """

    name: LayerName
    passed: bool
    reason: str = ""
    skipped: bool = False
    errors: list[RuleError] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class GuardVerdict(BaseModel):
    """Aggregate verdict across all evaluation layers.

    ``passed`` is True iff every non-skipped layer passed. ``output`` is the
    original payload passed into :meth:`Guard.evaluate`, forwarded for
    convenience (README Quick Start: ``forward(verdict.output)``).
    """

    passed: bool
    layers: list[LayerVerdict] = Field(default_factory=list)
    output: Any = None
