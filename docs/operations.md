# V1.6 operations and cost controls

The [operations profile](../config/operations.toml) enables metrics on loopback. The default profile keeps telemetry off, and existing control fingerprints stay unchanged until you opt in. Run from the repository root. Combine the settings you need in one trusted local TOML overlay.

## Start locally

Install the optional integrations and start the demo API with a fresh token.

```sh
python -m pip install '.[operations]'
export AI_API_TOKEN="$(openssl rand -hex 32)"
python -m aitrust --config config/operations.toml serve
```

Use a client with the same token to make a request. The default demo uses local retrieval. Provider-specific panels populate only with managed routes.

```sh
curl -fsS -H "Authorization: Bearer $AI_API_TOKEN" \
  -H 'Content-Type: application/json' -d '{"question":"shipping"}' \
  http://127.0.0.1:8080/v1/ask
curl -fsS http://127.0.0.1:9464/metrics
python -m aitrust --config config/operations.toml operations
```

The operations command reads the configured JSONL or SQLite audit history. It returns request outcomes, error fraction, mean and nearest-rank P95 execution times, alert counts, managed route latency and token and cost totals. Security decisions are excluded. Use a separate audit file for each deployment and tenant. The report loads the file into memory, so rotate large logs. The existing usage command remains available.

## Prometheus and Grafana

From the same Linux host with Docker Compose and host networking available, start the optional monitoring stack.

```sh
export GRAFANA_PASSWORD="$(openssl rand -hex 24)"
docker compose -f monitoring/compose.yaml up -d
```

Open [AI Trust Operations](http://127.0.0.1:3000/d/aitrust-ops) as admin with the password you set. [Prometheus](http://127.0.0.1:9090) scrapes every five seconds. Allow multiple samples for rates. The eight panels cover outcomes, P95 latency, token rates, hourly estimated USD, provider failures, alerts, unpriced attempts and notification failures. Stop with `docker compose -f monitoring/compose.yaml down`. This local setup does not provision durable monitoring storage or public network access.

The CLI starts the metrics listener alongside serve. Embedded applications can use `server, thread = engine.ops.metrics.serve(9464)` and call `server.shutdown()` and `server.server_close()` during teardown. Counters reset on restart. Only the metrics listener and dashboard process data from the current monitoring session. Keep these services on trusted hosts. Assign each worker its own port and scrape target if needed. Change the Prometheus target when changing metrics_port.

## Managed provider budgets

Copy the [gateway configuration](../config/providers.example.toml) to config/local-operations.toml. Keep only approved routes. Configure your real rates with input_usd_per_million and output_usd_per_million on every route. Add this section to the same file.

```toml
[telemetry]
enabled = true
daily_budget_usd = "5.00"
metrics = true
window = 30
sigma = 3
slow_ms = 5000
cooldown_seconds = 300
```

The USD amount is a positive decimal string with up to six fractional digits. Every managed call, including retries and fallback attempts, reserves funds under a SQLite write lock before dispatch. The estimate counts one input token per UTF-8 byte of system and user messages, adds 512 tokens for framing and reserves the full output cap. The ledger rounds charges up to the next microdollar. A denied reservation returns a blocked result with reason spend_limit. The V1.5 validation runner stops on that condition.

Reported usage replaces the reservation using the configured rates. Unreported usage, timeouts and crashes retain the reservation. This can stop work early. Actual charges can exceed the reservation if reported usage exceeds the estimate. Provider-side charges such as tools, cached tokens, taxes, reasoning and model-specific billing can differ. Keep provider-side limits and reconcile statements separately. Embeddings, connectors, direct chat and local tools fall outside this ledger.

The daily bucket uses the UTC date at reservation time and the knowledge tenant. The ledger sits beside the audit log with the suffix .budget.sqlite. Workers sharing the same local file, tenant and settings share the limit. Changing the audit path, deleting the ledger or using another host creates a separate budget. Protect the ledger and keep it during audit rotation. Count-based limits and circuit breakers remain per engine.

## Tracing and Langfuse

Set otlp_url to the full OTLP/HTTP traces endpoint such as http://127.0.0.1:4318/v1/traces. Set langfuse to true to export directly to Langfuse using LANGFUSE_BASE_URL, LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY. These settings can coexist for metadata-only export. Use HTTPS outside loopback. Review standard OpenTelemetry environment settings before use, especially global exporter headers and resource attributes. Isolate credentials by destination.

The API accepts incoming W3C traceparent context. Each engine request has a span with nested managed-generation attempts. Attempts record provider, route, model, outcome and available usage and cost. The audit trace_id connects a request to its distributed trace. The request trace field stays unique for the audit store. Strip untrusted trace headers at ingress if callers should not influence sampling. The SDK batches exports. In a long-lived embedding, call `engine.ops.traces.provider.shutdown()` when finished.

Content capture defaults to false. To export successful, filtered user questions and final answers, enable capture_content with the [secure profile](security.md), enable langfuse and leave otlp_url empty. This path omits raw retrieved documents and blocked content. Masking depends on your detectors and can miss personal data. Obtain approval for the destination, data scope and retention before enabling it. Avoid sensitive model names and route IDs.

## Alert behavior

With telemetry enabled, the audit event includes an alerts list. Slow requests, request errors, call and spending limits, unknown costs and cost spikes have distinct labels. A spike is a priced attempt above the previous full per-route window mean plus sigma times the population standard deviation. The window resets on engine restart. Use a long-lived engine to accumulate a baseline.

Set webhook to true and AITRUST_ALERT_URL to a trusted HTTPS or loopback HTTP endpoint without URL credentials or query parameters. A POST contains only the request trace, alert names and status. Delivery is synchronous with a two-second socket timeout. Redirects are rejected. A failed delivery is recorded and does not change the model result. The per-type cooldown applies even after failure. Use an internal relay for authenticated delivery, persistence and retries.

## Verification

Run `python -m pip install '.[operations,security]'` and `python -m unittest discover -s tests -p test_operations.py -v`. CI also runs an isolated Docker smoke test, checks a real scrape and executes every dashboard query. Trace and webhook receivers are local fixtures. No paid model or hosted monitoring account is required.
