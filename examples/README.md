# output-guard examples

Three runnable scripts that exercise output-guard end-to-end **without
requiring an LLM API key**. Each script is self-contained; just install the
library and run it.

```bash
pip install -e .
python examples/rule_only.py
python examples/rule_judge_mocked.py
python examples/golden_regression.py
```

| Script | What it shows | Real LLM? |
|---|---|---|
| `rule_only.py` | Rule layer alone — pydantic schema + declarative constraints, two outputs (one allowed, one blocked). | No |
| `rule_judge_mocked.py` | Rule → Judge fail-fast pipeline with a stubbed OpenAI client. Demonstrates how to plug a real client in production. | Mocked |
| `golden_regression.py` | Record verdicts to a JSONL regression set, then re-verify after a config change to surface the drift. | No |

For a real Judge layer call, install the optional extra and export your key:

```bash
pip install 'output-guard[judge]'
export OPENAI_API_KEY=sk-...
# point OPENAI_BASE_URL at any compatible endpoint (Azure, vLLM, ...) if needed
```

The `demo/demo_golden.py` script is a longer end-to-end walk-through if you
want to see the Golden layer used as a CI gate.
