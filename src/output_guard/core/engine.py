"""Guard orchestrator: load config, run layers fail-fast, aggregate verdict.

Layers implement the :class:`EvaluationLayer` protocol (``name`` attribute +
``evaluate`` method). The engine is layer-agnostic: it iterates whatever layers
are registered, in order, and aggregates their verdicts.

Config ingress (see also :mod:`output_guard.config`):

- :meth:`Guard.from_yaml`    — thin wrapper: ``load_config(path)`` → ``from_config``
- :meth:`Guard.from_config`  — build a Guard from an already-merged dict
                               (yaml + env already resolved upstream)
"""
from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from output_guard.core.verdict import GuardVerdict, LayerVerdict


@runtime_checkable
class EvaluationLayer(Protocol):
    """Protocol that every evaluation layer must satisfy.

    Attributes:
        name: Layer identifier (must be a valid ``LayerName`` literal).

    Methods:
        evaluate: Evaluate a structured output and return a verdict.
    """

    name: str

    def evaluate(self, output: dict) -> LayerVerdict: ...


class Guard:
    """Top-level entry point. Hold the configured layer pipeline."""

    def __init__(
        self,
        layers: list[EvaluationLayer],
        *,
        default_run_all: bool = False,
    ) -> None:
        """
        :param layers: ordered list of :class:`EvaluationLayer` instances.
        :param default_run_all: default for :meth:`evaluate`'s ``run_all``
            parameter. Populated from the merged config's top-level
            ``run_all`` key so yaml / env can flip the pipeline default
            without every caller passing the flag.
        """
        self._layers = layers
        self._default_run_all = default_run_all

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------
    @classmethod
    def from_yaml(cls, path: str | Path) -> Guard:
        """Load a guard definition from a YAML file (thin wrapper).

        Delegates to :func:`output_guard.config.load_config` then
        :meth:`from_config`. Preferred entry point for scripts / demos
        with a single explicit path; for layered overrides (env, CLI)
        call :func:`load_config` / :meth:`from_config` directly.
        """
        from output_guard.config import load_config

        cfg = load_config(path)
        return cls.from_config(cfg)

    @classmethod
    def from_config(cls, cfg: dict[str, Any]) -> Guard:
        """Build a :class:`Guard` from an already-merged config ``dict``.

        MVP behaviour:
            * ``layers.rule``   → built into a :class:`RuleLayer`
            * ``layers.judge``  → built into a :class:`JudgeLayer`
              (unless ``enabled: false``)
            * ``layers.golden`` → warning ``"MVP ignores golden layer"``
            * missing ``layers.rule`` → empty pipeline (``evaluate`` will
              trivially pass)
            * top-level ``run_all`` → default for ``evaluate(run_all=...)``
        """
        return cls._from_dict(cfg)

    @classmethod
    def _from_dict(cls, raw: dict[str, Any]) -> Guard:
        from output_guard.layers.rule import RuleLayer, RuleLayerConfig

        layers_section = raw.get("layers", {}) or {}
        built: list[EvaluationLayer] = []

        rule_section = layers_section.get("rule")
        if rule_section is not None:
            config = RuleLayerConfig.model_validate(rule_section)
            built.append(RuleLayer(config))

        judge_section = layers_section.get("judge")
        if judge_section is not None:
            from output_guard.layers.judge import JudgeLayer, JudgeLayerConfig

            judge_config = JudgeLayerConfig.model_validate(judge_section)
            if judge_config.enabled:
                built.append(JudgeLayer(judge_config))
            # enabled=false: deliberately do not construct JudgeLayer.
            # This avoids paying the openai import + client init cost,
            # which is the whole point of the "CI kill-switch" use case.

        if "golden" in layers_section:
            warnings.warn(
                "MVP ignores golden layer (TASK_golden_layer_mvp)",
                UserWarning,
                stacklevel=2,
            )

        default_run_all = bool(raw.get("run_all", False))
        return cls(built, default_run_all=default_run_all)

    # ------------------------------------------------------------------
    # Evaluation
    # ------------------------------------------------------------------
    def evaluate(
        self,
        output: dict,
        *,
        run_all: bool | None = None,
    ) -> GuardVerdict:
        """Run the layer pipeline and aggregate a :class:`GuardVerdict`.

        :param output:  the structured output to evaluate. MVP requires a dict.
        :param run_all: if True, run every layer even if one fails; if
                        False, fail-fast. ``None`` (the default) means
                        "use ``default_run_all`` from the config", which
                        itself defaults to ``False``.
        """
        if not isinstance(output, dict):
            raise TypeError(
                f"Guard.evaluate expects a dict output, got {type(output).__name__}"
            )
        effective_run_all = (
            self._default_run_all if run_all is None else run_all
        )

        results: list[LayerVerdict] = []
        first_failed = False
        for layer in self._layers:
            if first_failed and not effective_run_all:
                results.append(
                    LayerVerdict(
                        name=layer.name,
                        passed=False,
                        skipped=True,
                        reason="skipped due to fail-fast",
                    )
                )
                continue
            verdict = layer.evaluate(output)
            results.append(verdict)
            if not verdict.passed and not verdict.skipped:
                first_failed = True

        passed = all(v.passed or v.skipped for v in results) and not first_failed
        return GuardVerdict(passed=passed, layers=results, output=output)
