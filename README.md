# output-guard

English | [简体中文](README.zh-CN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Status: alpha](https://img.shields.io/badge/status-alpha-orange.svg)](#project-status)

**output-guard** is a lightweight Python library that decides whether a single
LLM / agent structured output is safe to forward downstream. It is a
**production governance gate**, not a benchmarking suite.

> Not a benchmark runner. An inference-time gate on a single LLM output.

## How output-guard is different

| Tool | Primary job | Dataset-level aggregation | Production hot-path |
|---|---|---|---|
| **output-guard** | Per-output governance gate | No | **Yes** |
| RAGAS | Offline RAG benchmarking with reference answers | Yes | No |
| DeepEval | Test-suite style LLM evaluation (pytest-like) | Yes | Partial |
| Promptfoo | Prompt / model comparison across a test set | Yes | No |

If you need leaderboards, dataset scoring, or prompt A/B — use RAGAS, DeepEval,
or Promptfoo. If you need a fast per-output *allow / block* decision on the
edge of a model call — that is output-guard.

## Three-Layer Evaluation Model

output-guard runs its checks in a fixed, cost-ordered pipeline. Each layer
returns a `LayerVerdict`; the aggregate `GuardVerdict` is fail-fast by default.

```mermaid
flowchart LR
    IN[LLM / Agent<br/>structured output] --> R[Rule layer<br/>pydantic schema<br/>+ constraints]
    R -->|pass| J[Judge layer<br/>LLM-as-judge<br/>semantic checks]
    J -->|pass| G[Golden layer<br/>regression set<br/>snapshot diff]
    G -->|pass| OK[GuardVerdict: allow]
    R -->|fail| BLOCK[GuardVerdict: block]
    J -->|fail| BLOCK
    G -->|fail| BLOCK
```

| Layer | Purpose | Latency | LLM needed |
|-------|---------|---------|------------|
| **Rule** | pydantic v2 schema validation + declarative constraints (range, regex, enum, length) | &lt;1 ms | No |
| **Judge** | LLM-as-judge semantic checks (tone, safety, factuality, policy) via OpenAI-compatible API | ~1-5 s | Yes |
| **Golden** | Regression harness: known input → expected verdict snapshots, four-way diff on re-play | ~10 ms | No |

The layers are **extensible** — future checks (e.g. statistical drift) can be
added without breaking the public interface.

## Why output-guard

Modern agent stacks emit structured outputs — JSON blobs, tool calls, plans —
that are consumed by other services, stored in databases, or shown to users.
When the model misbehaves, the blast radius is large. output-guard sits on the
edge of the model call and answers one question:

> *Should this specific output be allowed through?*

If the answer is *no*, you get a structured `GuardVerdict` that names the
failing layer and explains why, so you can log, retry, reroute, or block
**before the bad output reaches anything fragile**.

## Quick Start

### Install

```bash
pip install output-guard             # Rule + Golden layers (zero external LLM deps)
pip install 'output-guard[judge]'    # + Judge layer (OpenAI-compatible SDK)
```

### Define a guard

```yaml
# output-guard.yaml
name: qa-output-guard
layers:
  rule:
    schema:
      answer:
        type: str
        min_length: 1
        max_length: 200
      confidence:
        type: float
        ge: 0.0
        le: 1.0
      sources:
        type: list
        min_length: 1
```

### Use it in code

```python
from output_guard import Guard

# Single explicit file:
guard = Guard.from_yaml("output-guard.yaml")

# Or layered (yaml in CWD / project root + OUTPUT_GUARD_* env overrides):
from output_guard import load_config
cfg = load_config()
guard = Guard.from_config(cfg)

verdict = guard.evaluate(output={
    "answer": "Paris",
    "confidence": 0.92,
    "sources": ["wikipedia"],
})

if verdict.passed:
    forward(verdict.output)
else:
    for layer in verdict.layers:
        if not layer.passed:
            log.warning("blocked by %s: %s", layer.name, layer.reason)
```

### Configuration sources (in priority order)

1. CLI flags (`--config`, `--disable-judge`, `--enable-judge`)
2. Environment variables (whitelisted set, `OUTPUT_GUARD_*` prefix):
   - `OUTPUT_GUARD_RUN_ALL` · `OUTPUT_GUARD_JUDGE_ENABLED`
   - `OUTPUT_GUARD_JUDGE_MODEL` · `OUTPUT_GUARD_JUDGE_BASE_URL`
   - `OUTPUT_GUARD_LOG_LEVEL`
3. `output-guard.yaml` in the current working directory
4. `output-guard.yaml` next to the project root (`pyproject.toml` / `.git`)

`OPENAI_API_KEY` and `OPENAI_BASE_URL` are read by the OpenAI SDK directly —
output-guard does not redefine them.

## API Overview

| Symbol | Purpose |
|---|---|
| `Guard.from_yaml(path)` | Load a single yaml file. |
| `Guard.from_config(cfg: dict)` | Build a Guard from an already-merged config dict. |
| `load_config(path=None)` | Search paths → load yaml → overlay env → return dict. |
| `Guard.evaluate(output)` | Run the layer pipeline, return a `GuardVerdict`. |
| `GuardVerdict` | `.passed: bool`, `.layers: list[LayerVerdict]`, `.output` (passthrough). |
| `LayerVerdict` | `.name`, `.passed`, `.reason`, layer-specific `.details`. |
| `GoldenSet` | Regression harness — `record(...)` snapshots verdicts, `verify(...)` diffs them. |
| `output-guard golden record / verify` | CLI entry points for the Golden layer. |

See `docs/design/ADR-001-tech-stack-and-architecture.md` for the full
architectural sketch, and `examples/` for runnable teaching scripts.

## Project Status

output-guard is **alpha**. The architecture and public API surface are frozen
(see `docs/design/ADR-001-*.md`) but may still change between minor versions
until 0.2. Issues and design discussion are welcome; PR review cycles are not
guaranteed until the core API stabilises.

## Project Structure

```
output-guard/
├── src/output_guard/         # library source
│   ├── core/                 # GuardVerdict, LayerVerdict, engine
│   ├── layers/               # rule / judge
│   ├── golden/               # regression harness
│   ├── config/               # yaml + env loader
│   └── cli/                  # typer CLI entry point
├── tests/                    # pytest suite (108 tests)
├── examples/                 # runnable teaching scripts (zero LLM cost)
├── demo/                     # standalone end-to-end demo
├── docs/design/              # ADRs — source of truth for decisions
├── output-guard.yaml         # example guard definition
├── LICENSE · CONTRIBUTING.md · CODE_OF_CONDUCT.md
└── pyproject.toml
```

## Contributing

Bug reports and design discussion are welcome at
[issues](https://github.com/xinqianz/output-guard-oss/issues). Before opening a PR
please read [CONTRIBUTING.md](CONTRIBUTING.md) — note the alpha-stage caveat.

All participation is subject to the
[Code of Conduct](CODE_OF_CONDUCT.md).

## License

[MIT](LICENSE) &copy; 2026 output-guard contributors.
