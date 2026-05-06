"""output-guard · production governance gate for structured LLM/agent outputs.

Public API (see README § API Overview and ADR-001 § Key Interfaces):

    from output_guard import Guard, load_config

    # Single-file usage:
    guard = Guard.from_yaml("output-guard.yaml")
    verdict = guard.evaluate(output={"answer": "...", "confidence": 0.9})

    # Layered (yaml + env + explicit overrides):
    cfg = load_config()                       # search → load → merge env
    cfg["layers"]["judge"]["enabled"] = False # programmatic override
    guard = Guard.from_config(cfg)

Regression harness (Golden layer MVP):

    from output_guard import GoldenSet

    gs = GoldenSet("regression.jsonl")
    gs.record(guard, output={...}, guard_yaml_path="output-guard.yaml")
    report = gs.verify(guard, guard_yaml_path="output-guard.yaml")
"""
from output_guard.config import load_config
from output_guard.core.engine import EvaluationLayer, Guard
from output_guard.core.verdict import (
    GuardVerdict,
    LayerVerdict,
    RuleError,
)
from output_guard.golden import (
    DiffEntry,
    EntrySnapshot,
    GoldenEntry,
    GoldenSet,
    LayerSnapshot,
    VerifyReport,
)
from output_guard.layers.judge import JudgeLayer, JudgeLayerConfig

__all__ = [
    "DiffEntry",
    "EntrySnapshot",
    "EvaluationLayer",
    "GoldenEntry",
    "GoldenSet",
    "Guard",
    "GuardVerdict",
    "JudgeLayer",
    "JudgeLayerConfig",
    "LayerSnapshot",
    "LayerVerdict",
    "RuleError",
    "VerifyReport",
    "load_config",
]

__version__ = "0.1.0.dev0"
