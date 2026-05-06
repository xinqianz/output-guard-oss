# output-guard

[English](README.md) | 简体中文

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Status: alpha](https://img.shields.io/badge/status-alpha-orange.svg)](#项目状态)

**output-guard** 是一个轻量 Python library · 用来判断单条 LLM / agent 结构化输出是否可以安全转发到下游。它是 **production governance gate** · 不是 benchmarking suite。

> Not a benchmark runner. An inference-time gate on a single LLM output.

## output-guard 与同类工具的区别

| 工具 | 主要职责 | 数据集级聚合 | 生产 hot-path |
|---|---|---|---|
| **output-guard** | 单条输出治理 gate | 否 | **是** |
| RAGAS | 离线 RAG benchmarking · 需 reference answers | 是 | 否 |
| DeepEval | 类 pytest 风格的 LLM 测试套件 | 是 | 部分 |
| Promptfoo | 跨测试集的 prompt / model 比较 | 是 | 否 |

如果你需要 leaderboard / 数据集打分 / prompt A/B · 用 RAGAS / DeepEval / Promptfoo。如果你需要在模型调用边缘做单条输出的 *allow / block* 快速决策 —— 那就是 output-guard。

## 三层评估模型

output-guard 按固定的、按成本递增的 pipeline 跑检查。每层返回一个 `LayerVerdict`；聚合的 `GuardVerdict` 默认 fail-fast。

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

| 层 | 职责 | 延迟 | 是否需要 LLM |
|-------|---------|---------|------------|
| **Rule** | pydantic v2 schema 校验 + 声明式约束（range / regex / enum / length） | &lt;1 ms | 否 |
| **Judge** | LLM-as-judge 语义检查（语气 / 安全 / 事实性 / 政策）· 走 OpenAI-compatible API | ~1-5 s | 是 |
| **Golden** | 回归 harness：已知 input → 期望 verdict 的 snapshot · 重放时做四档 diff | ~10 ms | 否 |

各层是**可扩展**的 —— 未来加新类型检查（如统计漂移）不会破坏公开接口。

## 为什么需要 output-guard

现代 agent 栈会产生大量结构化输出 —— JSON 块、tool call、计划等 —— 它们会被其他服务消费、写入数据库或展示给用户。一旦模型行为异常 · 影响半径很大。output-guard 站在模型调用边缘 · 只回答一个问题：

> *这条具体的输出该不该放行？*

如果答案是 *否* · 你会拿到一个结构化的 `GuardVerdict` · 它指明哪一层失败、原因是什么 · 让你能在坏输出抵达任何脆弱组件**之前**做日志、重试、改路由或阻断。

## 快速开始

### 安装

```bash
pip install output-guard             # Rule + Golden 层（无外部 LLM 依赖）
pip install 'output-guard[judge]'    # + Judge 层（OpenAI-compatible SDK）
```

### 定义 guard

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

### 在代码里用

```python
from output_guard import Guard

# 显式指定 yaml 文件：
guard = Guard.from_yaml("output-guard.yaml")

# 或者走分层加载（CWD / 项目根的 yaml + OUTPUT_GUARD_* env override）：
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

### 配置来源（按优先级从高到低）

1. CLI flags（`--config` · `--disable-judge` · `--enable-judge`）
2. 环境变量（白名单 · `OUTPUT_GUARD_*` 前缀）：
   - `OUTPUT_GUARD_RUN_ALL` · `OUTPUT_GUARD_JUDGE_ENABLED`
   - `OUTPUT_GUARD_JUDGE_MODEL` · `OUTPUT_GUARD_JUDGE_BASE_URL`
   - `OUTPUT_GUARD_LOG_LEVEL`
3. 当前工作目录的 `output-guard.yaml`
4. 项目根的 `output-guard.yaml`（`pyproject.toml` / `.git` 锚点）

`OPENAI_API_KEY` 和 `OPENAI_BASE_URL` 由 OpenAI SDK 直接读 —— output-guard 不重定义它们。

## API 概览

| 符号 | 用途 |
|---|---|
| `Guard.from_yaml(path)` | 从单个 yaml 文件加载。 |
| `Guard.from_config(cfg: dict)` | 从已合并的 config dict 构造 Guard。 |
| `load_config(path=None)` | 搜路径 → 加载 yaml → 覆 env override → 返回 dict。 |
| `Guard.evaluate(output)` | 跑 pipeline · 返回 `GuardVerdict`。 |
| `GuardVerdict` | `.passed: bool` · `.layers: list[LayerVerdict]` · `.output`（passthrough）。 |
| `LayerVerdict` | `.name` · `.passed` · `.reason` · 各层特有的 `.details`。 |
| `GoldenSet` | 回归 harness —— `record(...)` 拍 snapshot · `verify(...)` 做 diff。 |
| `output-guard golden record / verify` | Golden 层的 CLI 入口。 |

完整架构 sketch 见 `docs/design/ADR-001-tech-stack-and-architecture.md`；可运行的教学脚本见 `examples/`。

## 项目状态

output-guard 处于 **alpha** 阶段。架构与公开 API surface 已冻结（见 `docs/design/ADR-001-*.md`）· 但 0.2 之前 minor 版本之间仍可能调整。欢迎提 issue 和设计讨论；在核心 API 稳定之前不保证 PR review 周期。

## 项目结构

```
output-guard/
├── src/output_guard/         # library 源码
│   ├── core/                 # GuardVerdict / LayerVerdict / engine
│   ├── layers/               # rule / judge
│   ├── golden/               # 回归 harness
│   ├── config/               # yaml + env loader
│   └── cli/                  # typer CLI 入口
├── tests/                    # pytest 套件（108 tests）
├── examples/                 # 可运行的教学脚本（zero LLM cost）
├── demo/                     # 独立端到端 demo
├── docs/design/              # ADR — 决策的 single source of truth
├── output-guard.yaml         # 示例 guard 定义
├── LICENSE · CONTRIBUTING.md · CODE_OF_CONDUCT.md
└── pyproject.toml
```

## 贡献

Bug 报告和设计讨论欢迎到 [issues](https://github.com/xinqianz/output-guard-oss/issues)。提 PR 前请先读 [CONTRIBUTING.md](CONTRIBUTING.md) —— 注意 alpha 阶段说明。

所有参与者都需遵守 [Code of Conduct](CODE_OF_CONDUCT.md)。

## License

[MIT](LICENSE) &copy; 2026 output-guard contributors.
