# V1.1 provider and gateway guide

The managed gateway sends non-streaming text requests to approved HTTP endpoints. The default profile stays offline. Existing direct and local_fallback configurations continue to work. Managed routing, per-attempt metrics and circuit breakers require both selectors below.

## Try a local endpoint

Start an Ollama instance with a model you have installed. Edit the model name in a copy of [ollama.toml](../config/ollama.toml) if needed. The example assumes a loopback endpoint on the same host as the Python process.

```sh
python -m aitrust --config config/ollama.toml check
python -m aitrust --config config/ollama.toml modules
python -m aitrust --config config/ollama.toml ask "shipping"
python -m aitrust --config config/ollama.toml usage
```

The check runs local validation only. The ask command makes a real call. For repeated requests use one long-lived Engine or serve process. Container loopback points to the container itself.

## Configure other providers

Copy [providers.example.toml](../config/providers.example.toml) to the ignored config/local.toml. Remove all unapproved routes. Every configured route can receive the full question and retrieved records, including during retries. Verify endpoint ownership, model access, data residency and cost before enabling calls. Only trusted operators should edit configuration. Endpoints are operator-supplied and are not restricted to vendor domains.

Set model.provider and modules.gateway to managed. Replace model or deployment placeholders, set relevant environment variables outside Git, check the configuration, and raise operations.max_remote_calls from zero to your approved limit. Every attempt, including Ollama and retries, consumes one call. The server token is separate. Use separate credentials per destination. Do not point the model client at the local framework's /v1/ask endpoint.

| Provider ID | Protocol and required setting |
|---|---|
| openai | [Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create), bearer token |
| azure_openai | [Azure OpenAI v1](https://learn.microsoft.com/en-us/azure/ai-foundry/openai/latest), deployment name and api-key |
| anthropic | [Messages](https://platform.claude.com/docs/en/api/messages/create), x-api-key and version header |
| gemini | [GenerateContent](https://ai.google.dev/api/generate-content), x-goog-api-key and base path ending in /models |
| mistral | [OpenAI-compatible chat](https://docs.mistral.ai/inference/conversations/chat-completion), bearer token |
| ollama | [Local chat](https://docs.ollama.com/api/chat), optional bearer token |
| custom | Chat Completions compatible endpoint accepting max_tokens and bearer authentication |

The implementation supports plain text and selected usage fields. Model-specific parameters, streaming, tool calls and multimodal content need separate adapters. HTTP is allowed only for loopback. Redirects are disabled. Provider responses are limited to 1 MB.

## Routing behaviour

- **priority** tries routes in configuration order. **round_robin** rotates the first choice on each request. **cost** sorts by estimated input length (roughly four characters per token) and the configured maximum output tokens. Cost mode requires both USD rates per million tokens on every route. Rates come from the operator.
- max_attempts covers all destinations combined, with a maximum of eight attempts. A pass tries each eligible route once before exponential backoff capped at two seconds. The next pass starts at the same priority. With fewer attempts than routes, some routes may never be tried.
- Timeouts, eligible transport failures and HTTP 408, 429, 500, 502, 503 and 504 permit retry. Retry-After can defer a route. A failed threshold opens that route's circuit for cooldown_seconds. The next eligible request probes it. Success clears the failure count.
- The rolling 60-second rate window is per route. No available route gives gateway_unavailable. Budget exhaustion blocks the request. Authentication errors, certificate verification failures, malformed replies and policy decisions do not trigger provider fallback. Retrying after a timeout may incur duplicate provider charges.
- State is held in memory per engine. Workers do not share limits. The current engine lock serializes calls and backoff. Configure external limits before scaling. Network timeouts are per attempt.

## Evidence and cost

The modules command shows route IDs, model names and providers. The release fingerprint covers the routing configuration, including operator-supplied prices. Regenerate reviewed evidence after changes. The response and audit log contain attempt metadata. A received response may still be blocked by validation or output policy.

The usage command aggregates managed attempts from the configured JSONL or SQLite store by provider and route ID. Use stable, unique route IDs for separate models. Missing token counts or prices remain unknown. Subtotals exclude unpriced attempts and do not adjust for cache discounts, separate reasoning charges, taxes or provider-specific billing. Verify costs against provider statements. For optional daily USD reservations across local workers, see the [operations guide](operations.md).

## Offline verification

Run `python -m unittest discover -s tests -v`. The transport suite uses a loopback server and synthetic responses for every wire format. It does not access live providers or validate cloud deployments.
