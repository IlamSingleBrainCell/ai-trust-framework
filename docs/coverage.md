# Module contracts and coverage

Each row links to a Python package. Select the implementation in a TOML overlay. Use `model.provider` for models, `retrieval.provider` for retrieval, and `modules.<area>` for the other 13. Defaults are in [default.toml](../config/default.toml). The interface column lists positional arguments in order and the expected result. Functions receive trusted application configuration. See [tests](../tests/test_modules.py) for executable contracts.

| Area | Adapters | Interface | Production extension |
|---|---|---|---|
| 1 [models](../aitrust/modules/models) | extractive, first, chat, managed | question, documents, model settings → text or UNKNOWN | Connect a reviewed endpoint and evaluate its quality |
| 2 [engineering](../aitrust/modules/engineering) | benchmark | predict, labelled cases, revision → evaluation report | Training and experiment registry |
| 3 [serving](../aitrust/modules/serving) | in_process | model callable, question, documents, settings → text | Dedicated inference hosting and scaling |
| 4 [gateway](../aitrust/modules/gateway) | direct, local_fallback, [managed](gateway.md) | call, primary name → text | Cross-worker routing state |
| 5 [data](../aitrust/modules/data) | json, jsonl, [documents](knowledge.md) | source Path → validated id/text records | Connectors and data lineage |
| 6 [retrieval](../aitrust/modules/retrieval) | keyword, jaccard, [indexed](knowledge.md) | question, retrieval settings including reader → documents | Distributed retrieval and quality evaluation |
| 7 [storage](../aitrust/modules/storage) | jsonl, sqlite | audit Path, event → persist metadata | [Session and vector stores](knowledge.md) are configured separately |
| 8 [orchestration](../aitrust/modules/orchestration) | standard, grounded | question, retrieve, respond → response dictionary | [Reviewed workflows](agents.md) use a separate runner |
| 9 [tools](../aitrust/modules/tools) | read_only | handler, question, documents → JSON text | [MCP, A2A, OpenAPI and webhook workflow connectors](agents.md) |
| 10 [experience](../aitrust/modules/experience) | plain, numbered | text, documents → response dictionary | Web interface and feedback |
| 11 [security](../aitrust/modules/security) | basic, no_email | text, policy, input or output → allow boolean | Identity, isolation and privacy review |
| 12 [validation](../aitrust/modules/validation) | answered, verbatim | answer, documents → accept boolean | Independent factual and safety evaluation |
| 13 [observability](../aitrust/modules/observability) | metadata | trace, status, model, monotonic start, calls → event | Central traces and alerts |
| 14 [finops](../aitrust/modules/finops) | counter | requests or remote_calls, used, limits → allow boolean | Distributed budgets and billing reconciliation |
| 15 [infrastructure](../aitrust/modules/infrastructure) | local | settings → preflight report or exception | Managed provisioning and rollback |

## Register an adapter

Register a trusted function in the embedding process before creating the engine. TOML never imports executable code. A new adapter name selects the callable only in the registry where it was registered. Register custom tool handlers separately in `registry.tools` and list allowed names in `policy.tools`.

```python
from aitrust import Engine, Registry, load

def short_answer(text, docs):
    return len(text) <= 120 and bool(docs)

registry = Registry()
registry.register("validation", "short", short_answer)
cfg = load()
cfg["modules"]["validation"] = "short"
app = Engine(cfg, registry)
print(app.run("shipping"))
```

Use a new engine when changing configuration. Plugins run inside the host process with its permissions. Limit access to reviewed code. The read_only adapter serializes the handler's result and cannot prevent arbitrary side effects in a custom handler.

## Follow a request

The engine checks the request budget, input policy and tool allowlist. The orchestrator retrieves records and selects a response path. Model calls pass through the gateway, budget, serving and validation modules. Tool results skip model validation. Both paths apply output policy and response formatting. Event metadata records attempted routes, including fallback. Audit failures prevent successful delivery.

The strict overlay uses Jaccard ranking, a single matching passage, an email-pattern filter, a source requirement, exact passage matching and a separate SQLite audit file. It is a demonstration of policy composition. Email filtering misses other sensitive data and exact matching cannot verify the truth of a source.

The gateway fallback handles transport failures only. It never retries a quota denial. When using chat, make sure local extractive disclosure is acceptable before selecting fallback. Choose a new audit filename whenever changing storage formats.
