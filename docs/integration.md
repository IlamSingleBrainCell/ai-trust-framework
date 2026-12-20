# Configure a product

1. Copy `config/default.toml` to `config/local.toml`. You can remove unchanged keys from this overlay. Paths in settings resolve from the project root. Unknown keys and incorrect types are rejected.
2. Create `knowledge/private/product.json` as an array of objects with unique string IDs and nonempty text. Set `retrieval.source` to that relative path. Run `python -m aitrust --config config/local.toml check`.
3. Tune `top_k` and `min_matches` for word overlap. The sample English stop list lives in plugins.py. Add your own retrieval function for semantic search or permission filtering. Never share a single unrestricted index between tenants.
4. Configure character caps, blocked terms, allowed tools and source requirements. The simple substring filter is a demo safeguard. Treat retrieved content and answers as untrusted. Render answers as text.
5. To use a model, copy `config/gateway.toml` to a local overlay and replace the model name and endpoint. Set AI_MODEL_KEY through your environment. The chat adapter sends the question and matching records to that endpoint using bearer authentication. Review the provider's privacy terms first. HTTP is limited to loopback. Redirects are refused. No automatic retries or provider switching occur.
6. Run `python -m aitrust --config config/local.toml ask "shipping"`. Credentials are read at invocation. The check command verifies local data, audit directory access and the presence of chat credentials without contacting the provider. Python does not automatically load .env files.

## Extension contracts

See [custom.py](../examples/custom.py). Register trusted callables before constructing Engine. No arbitrary Python module paths are loaded from configuration.

| Registry | Arguments | Result |
|---|---|---|
| retrievers | question, retrieval settings | List of dictionaries with id and text |
| models | question, records, model settings | Answer string or UNKNOWN |
| tools | question, records | JSON-serializable read-only result |

Replace or extend the registry within your application. Set a matching provider name or allowed tool. All model names except extractive and first consume the model-call quota, including custom models. Only the caller selects tools. Never register side-effecting actions without independent authorization and approval enforcement. Return IDs and text only from trusted adapters.

## Operational behaviour

The CLI returns 0 for success, 1 for a policy block, abstention, failed adapter or incomplete assessment, and 2 for malformed configuration or command errors. The HTTP client must inspect status on successful requests. The API rejects oversized payloads and requires a bearer token. Auditing writes only trace ID, timing, provider name, status and cumulative model-call count. Audit write errors stop response delivery. Restrict file access and set a retention policy.

Default count limits are per Engine instance and reset on restart or each CLI invocation. They count requests and attempted model calls, not currency or tokens. For managed route spending limits, see [daily USD reservations](operations.md). Retrieval and tool costs need separate controls. For multi-worker deployment use an external gateway or shared budget service.
