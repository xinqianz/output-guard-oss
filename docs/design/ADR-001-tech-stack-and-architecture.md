# ADR-001: Tech Stack and Architecture

- **Status**: Accepted
- **Date**: 2026-05-03
- **Context**: 0→1 Init for output-guard — a pip-installable library for production governance of LLM/agent structured outputs.

## Decision

### Identity

**output-guard** evaluates whether a single LLM/agent structured output is safe to forward to downstream consumers. It is *not* a benchmarking suite (RAGAS/DeepEval/Promptfoo territory) — it is a production governance gate.

### Three-Layer Evaluation Model

| Layer | Purpose | Latency | LLM needed |
|-------|---------|---------|------------|
| **Rule** | Pydantic v2 schema validation + declarative constraints (range, regex, enum, cross-field) | <1 ms | No |
| **Judge** | LLM-as-judge semantic checks (tone, safety, factuality, policy) via OpenAI-compatible API | ~1-5 s | Yes |
| **Golden** | Regression set: known input→expected output pairs, similarity scoring | ~10 ms | Optional (embeddings) |

Evaluation runs layers in order: Rule → Judge → Golden. Each layer returns a `LayerVerdict` (pass/fail/skip + details). The aggregate `GuardVerdict` is fail-fast: first layer failure stops evaluation (configurable to run-all).

### Tech Stack

| Concern | Choice | Rationale |
|---------|--------|-----------|
| Language | Python ≥3.10 | Target audience, ecosystem fit |
| Schema/validation | pydantic v2 | Core to Rule layer; also used for config and verdict models |
| LLM client | OpenAI SDK (openai ≥1.0) | Prompt caching support; compatible with Azure, Anthropic proxies, local vLLM |
| CLI | typer | Lightweight, pydantic-friendly |
| Config format | YAML | PyYAML; human-editable guard definitions |
| Test | pytest + pytest-asyncio | Standard |
| Build | hatchling or setuptools + pyproject.toml | pip-installable |
| Linting | ruff | Fast, single-tool |

### Directory Layout

```
output-guard/
├── src/
│   └── output_guard/
│       ├── __init__.py          # public API surface
│       ├── core/
│       │   ├── verdict.py       # GuardVerdict, LayerVerdict models
│       │   └── engine.py        # orchestrator: run layers, aggregate
│       ├── layers/
│       │   ├── rule.py          # Rule layer (pydantic validation)
│       │   ├── judge.py         # Judge layer (LLM-as-judge)
│       │   └── golden.py        # Golden layer (regression set)
│       ├── config/
│       │   ├── loader.py        # YAML guard definition loader
│       │   └── models.py        # GuardConfig pydantic models
│       └── cli/
│           └── main.py          # typer CLI entry point
├── tests/
├── demo/                        # standalone demo script(s)
├── pyproject.toml
└── output-guard.yaml            # example guard definition
```

### Forbidden Patterns (Explicit Non-Goals)

- **No UI** — library + CLI only
- **No benchmarking** — no dataset-level aggregation, leaderboards, or statistical analysis
- **No model training** — no fine-tuning, no RLHF
- **No agent framework** — no chains, no tool orchestration; output-guard is a leaf dependency
- **No vendor lock-in** — LLM client must work with any OpenAI-compatible endpoint

### Key Interfaces (Sketch)

```python
# Public API (src/output_guard/__init__.py)
from output_guard import Guard

guard = Guard.from_yaml("output-guard.yaml")
verdict = guard.evaluate(output={"answer": "...", "confidence": 0.9})
# verdict.passed -> bool
# verdict.layers -> list[LayerVerdict]
```

```yaml
# output-guard.yaml (example)
name: qa-output-guard
layers:
  rule:
    schema:
      answer: {type: str, min_length: 1}
      confidence: {type: float, ge: 0.0, le: 1.0}
    constraints:
      - field: answer
        not_contains: ["TODO", "PLACEHOLDER"]
  judge:
    provider: openai
    model: gpt-4o-mini
    checks:
      - name: no_hallucination
        prompt_template: "..."
  golden:
    dataset: tests/golden/qa_pairs.jsonl
    similarity_threshold: 0.85
```

## Consequences

- Rule layer is zero-latency, zero-cost — should cover most production checks.
- Judge layer introduces LLM latency and cost — users opt in per-check.
- Golden layer requires maintaining a regression dataset — suited for CI, not hot-path.
- The three-layer model is extensible: future layers (e.g., statistical drift) can be added without breaking the interface.
