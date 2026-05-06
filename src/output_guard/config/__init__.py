"""Configuration loading + layered merge for output-guard.

This package owns three concerns kept deliberately separate from
``output_guard.core.engine`` so that :class:`Guard` stays a thin
orchestrator over an already-merged ``dict``:

- :mod:`output_guard.config.models`   — env override registry + GuardConfig schema
- :mod:`output_guard.config.loader`   — search paths + yaml load + env merge

Public API (re-exported from :mod:`output_guard`):

    from output_guard import load_config

    cfg = load_config()                   # search → load yaml → merge env
    cfg = load_config("custom.yaml")      # explicit path → load → merge env

The loader returns a plain ``dict`` (not a pydantic model) because the
existing layer configs (``RuleLayerConfig`` / ``JudgeLayerConfig``) already
``model_validate`` the relevant section. ``load_config`` therefore stays
schema-agnostic for the layer payloads and only enforces structure for
the env-overridable runtime fields.
"""
from output_guard.config.loader import (
    DEFAULT_CONFIG_FILENAME,
    LEGACY_CONFIG_FILENAME,
    load_config,
)
from output_guard.config.models import (
    ENV_OVERRIDE_REGISTRY,
    EnvOverrideSpec,
)

__all__ = [
    "DEFAULT_CONFIG_FILENAME",
    "ENV_OVERRIDE_REGISTRY",
    "EnvOverrideSpec",
    "LEGACY_CONFIG_FILENAME",
    "load_config",
]
