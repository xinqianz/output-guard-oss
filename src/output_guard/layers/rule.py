"""Rule layer: pydantic v2 schema validation + declarative constraints.

This layer turns a YAML mini-DSL schema into a dynamically generated
pydantic ``BaseModel`` and validates a single structured output against it.

Supported types       : ``str / int / float / bool / list / dict``
Supported constraints : ``required / min_length / max_length / ge / le /
                         gt / lt / enum / regex``

Scope fences (see TASK_rule_layer_mvp):
    * No nested schema (field whose value is an object)
    * No cross-field dependency
    * No custom predicates (``not_contains`` / ``contains`` / ...)
"""
from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model

from output_guard.core.verdict import LayerVerdict, RuleError

# ---------------------------------------------------------------------------
# Config models (consume the YAML ``layers.rule.schema`` section)
# ---------------------------------------------------------------------------

FieldType = Literal["str", "int", "float", "bool", "list", "dict"]

_PY_TYPE: dict[FieldType, type] = {
    "str": str,
    "int": int,
    "float": float,
    "bool": bool,
    "list": list,
    "dict": dict,
}


class FieldSpec(BaseModel):
    """Declarative spec for a single field in the Rule layer schema.

    Unknown keys are rejected (``extra="forbid"``) so typos in the YAML fail
    at config-load time rather than silently passing validation.
    """

    model_config = ConfigDict(extra="forbid")

    type: FieldType
    required: bool = True
    # Length (str / list)
    min_length: int | None = None
    max_length: int | None = None
    # Numeric (int / float)
    ge: float | None = None
    le: float | None = None
    gt: float | None = None
    lt: float | None = None
    # Value set / pattern
    enum: list[Any] | None = None
    regex: str | None = None


class RuleLayerConfig(BaseModel):
    """Top-level Rule layer config (the YAML ``layers.rule`` section)."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    # NOTE: ``constraints`` key from ADR-001 example is intentionally omitted
    # in MVP; custom predicates land in TASK_rule_layer_custom_constraints.
    # Field is named ``fields_`` internally to avoid shadowing BaseModel's
    # reserved ``schema`` attribute; alias ``schema`` keeps the YAML surface.
    fields_: dict[str, FieldSpec] = Field(alias="schema")

    @property
    def schema(self) -> dict[str, FieldSpec]:  # noqa: D401 - simple passthrough
        """Alias for ``fields_`` — keeps call-sites reading like the YAML."""
        return self.fields_


# ---------------------------------------------------------------------------
# Rule layer
# ---------------------------------------------------------------------------


class RuleLayer:
    """Validate structured outputs against a declarative schema.

    Build a dynamic pydantic model once at construction time; reuse it on
    every :meth:`evaluate` call so the hot-path cost is just a model call.
    """

    name = "rule"

    def __init__(self, config: RuleLayerConfig) -> None:
        self._config = config
        self._model = self._build_model(config.schema)

    # ------------------------------------------------------------------
    # Model construction
    # ------------------------------------------------------------------
    @staticmethod
    def _build_model(
        schema: dict[str, FieldSpec],
    ) -> type[BaseModel]:
        fields: dict[str, tuple[type, Any]] = {}
        for field_name, spec in schema.items():
            py_type = _PY_TYPE[spec.type]
            # pydantic Field carries the constraint metadata.
            # ``strict=True`` disables coercion (e.g. "3" -> 3) so a type
            # mismatch surfaces as a type_error instead of silently passing.
            field_kwargs: dict[str, Any] = {"strict": True}
            if spec.min_length is not None:
                field_kwargs["min_length"] = spec.min_length
            if spec.max_length is not None:
                field_kwargs["max_length"] = spec.max_length
            if spec.ge is not None:
                field_kwargs["ge"] = spec.ge
            if spec.le is not None:
                field_kwargs["le"] = spec.le
            if spec.gt is not None:
                field_kwargs["gt"] = spec.gt
            if spec.lt is not None:
                field_kwargs["lt"] = spec.lt
            if spec.regex is not None:
                field_kwargs["pattern"] = spec.regex

            annotated_type: Any = py_type
            if spec.required:
                default: Any = ...  # pydantic sentinel for "required"
            else:
                default = None
                annotated_type = py_type | None  # type: ignore[assignment]

            fields[field_name] = (
                annotated_type,
                Field(default, **field_kwargs),
            )

        model = create_model(  # type: ignore[call-overload]
            "DynamicRuleModel",
            __config__=ConfigDict(extra="allow"),
            **fields,
        )
        return model

    # ------------------------------------------------------------------
    # Evaluation
    # ------------------------------------------------------------------
    def evaluate(self, output: dict) -> LayerVerdict:
        if not isinstance(output, dict):
            # MVP contract: caller passes a dict. Upstream (Guard) guards this,
            # but keep a defensive check for direct RuleLayer use.
            return LayerVerdict(
                name="rule",
                passed=False,
                reason="output is not a dict",
                errors=[
                    RuleError(
                        field="",
                        error_type="type_error",
                        message=f"expected dict, got {type(output).__name__}",
                        actual_value=output,
                    )
                ],
            )

        errors: list[RuleError] = []

        # 1. Delegate built-in type / length / numeric / regex checks to pydantic
        try:
            self._model.model_validate(output)
        except ValidationError as exc:
            for err in exc.errors():
                errors.append(self._convert_pydantic_error(err, output))

        # 2. Enum check (pydantic Literal would force str-only enums; handle here)
        for field_name, spec in self._config.schema.items():
            if spec.enum is None:
                continue
            if field_name not in output:
                continue  # required-ness is handled by pydantic already
            value = output[field_name]
            if value not in spec.enum:
                errors.append(
                    RuleError(
                        field=field_name,
                        error_type="enum",
                        message=(
                            f"value {value!r} not in allowed set {spec.enum!r}"
                        ),
                        actual_value=value,
                    )
                )

        if errors:
            return LayerVerdict(
                name="rule",
                passed=False,
                reason=f"{len(errors)} rule error(s)",
                errors=errors,
            )
        return LayerVerdict(name="rule", passed=True, reason="ok")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _convert_pydantic_error(
        err: dict[str, Any],
        output: dict,
    ) -> RuleError:
        """Map one pydantic v2 error dict to our structured ``RuleError``."""
        loc_parts = [str(p) for p in err.get("loc", ())]
        field = ".".join(loc_parts)
        err_type = err.get("type", "validation_error")
        # Normalise a few common pydantic type tags to our short names
        tag = _PYDANTIC_TYPE_TO_ERROR_TYPE.get(err_type, err_type)
        message = err.get("msg", "")
        # Walk the output to recover the offending value; fall back to None
        actual: Any = output
        for part in loc_parts:
            if isinstance(actual, dict) and part in actual:
                actual = actual[part]
            else:
                actual = None
                break
        return RuleError(
            field=field,
            error_type=tag,
            message=message,
            actual_value=actual,
        )


_PYDANTIC_TYPE_TO_ERROR_TYPE: dict[str, str] = {
    "missing": "required",
    "string_type": "type_error",
    "int_type": "type_error",
    "float_type": "type_error",
    "bool_type": "type_error",
    "list_type": "type_error",
    "dict_type": "type_error",
    "string_too_short": "min_length",
    "string_too_long": "max_length",
    "too_short": "min_length",
    "too_long": "max_length",
    "greater_than_equal": "ge",
    "less_than_equal": "le",
    "greater_than": "gt",
    "less_than": "lt",
    "string_pattern_mismatch": "regex",
}


def _pattern_ok(value: str, pattern: str) -> bool:  # pragma: no cover - helper
    return re.search(pattern, value) is not None
