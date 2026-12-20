# Securing requests and agent approvals

The [secure profile](../config/secure.toml) is opt-in. The original profiles and demo container retain their local trust model. Use one deployment, signing authority, key and journal per tenant. Keep all configuration, plugins, administrative commands and filesystem access under operator control.

## Try it locally

Run these commands from the repository root in a fresh Python 3.11+ environment.

```sh
python -m pip install '.[security]'
python -m unittest discover -s tests -p test_security.py -v
python -m examples.secure
```

The example generates disposable keys and signed tokens in memory. It tests an allowed question, a denied workflow and an operator workflow. It deletes the temporary journal and audit log on exit. Never deploy its token issuer.

## Configure a resource server

1. Copy `config/secure.toml` to `config/local-security.toml`. Replace the issuer and audience with the exact values for your API. Set `knowledge.tenant` to the tenant in your access tokens. The example uses `demo`.
2. Configure your OAuth2 provider to issue short-lived RS256 access tokens with a header type of `at+jwt`, a stable string subject, integer issued-at and expiry times, issuer, audience, tenant and a string array named `roles`. Set `AITRUST_PUBLIC_KEY` to the multiline PEM public key (RSA, 2048 bits or larger). The application validates bearer tokens locally. Login, token issuance, revocation and signing-key rotation remain with your identity infrastructure. Reload the service when replacing the pinned key.
3. For workflows, provision a persistent, randomly generated 32-byte key encoded in standard Base64 through `AITRUST_CHECKPOINT_KEY` or Vault. Generate it once using `openssl rand -base64 32` in a secure provisioning environment. Store it separately from the database and its backups.
4. Run the checks and start the loopback HTTP server. Use a hardened TLS gateway with request size and rate limits for network access.

```sh
python -m aitrust --config config/local-security.toml check
python -m aitrust --config config/local-security.toml serve
```

Supply `Authorization: Bearer <access token>` on each JSON POST. The secure CLI reads `AITRUST_ACCESS_TOKEN` for ask and workflow commands. It rejects caller-supplied actors, reviewers and session IDs. The static demo token cannot authenticate a secure request.

| POST route | Required role | JSON fields |
| --- | --- | --- |
| /v1/ask | user | question |
| /v1/ask | operator | question, tool |
| /v1/workflow/start | operator | question |
| /v1/workflow/status | reviewer | run_id |
| /v1/workflow/approve | reviewer | run_id, approval_id |
| /v1/workflow/reject | reviewer | run_id, approval_id |

Roles are independent. Only assign reviewer to people allowed to inspect all tenant runs. A pending start returns the run ID and an approval object. The reviewer reads status, checks the destination and payload, then submits the approval object's ID with the run ID. The same issuer and subject cannot start and decide a run, even with both roles. Use one stable subject per human. Service accounts cannot prove a human was present.

In Python call `engine.security.request(token, "ask", {"question": "shipping"})` at the application boundary. The low-level Engine and Workflow methods are trusted internals. Do not expose them, administrative CLI commands, or arbitrary configuration selection to clients.

## Optional services

Set full endpoint URLs in the security section. Use HTTPS outside loopback. Clients bypass proxy environment settings, reject redirects and cap responses at 1 MiB. The configured timeout applies to socket operations. A configured service failure blocks the affected operation.

- **Open Policy Agent** — Load [the sample Rego policy](../trust/access.rego) into OPA 1.x and set `opa_url` to the decision endpoint. The input contains the pseudonymous actor, tenant, roles, action and tool. Only a boolean true result can pass after local role checks. The sample permits the demo tenant and denies direct tool calls. Workflow connectors still use the plan allowlist and individual approvals. OPA evaluates the request action, without seeing the connector payload.
- **HashiCorp Vault** — Set `vault_url` to the KV v2 data endpoint and provide a read-only `VAULT_TOKEN`. Store the Base64 value under `checkpoint_key`. The engine reads it once at startup. There is no fallback to an environment key on Vault failure. Provider and connector credentials continue to use their existing environment settings.
- **Microsoft Presidio** — Point `presidio_url` to the Analyzer /analyze endpoint. It receives unmasked English text, so place it within your trusted data boundary. Detected spans are merged and replaced locally. Without this service only a basic email pattern is masked. Test recognizers on your own data. Neither mode guarantees removal of all sensitive content.

The existing policy checks length and blocked terms. The secure path masks questions before retrieval, selected document text and identifiers before model calls, and answers and step outputs before handoff or storage. Ingestion, source documents, index construction, embeddings created during ingestion and custom plugin internals need separate data controls. Review content before indexing.

## Storage and recovery

Workflow state uses AES-256-GCM with fresh nonces and authenticated tenant, run ID and revision. Event metadata remains readable. Keep the database private and protect it against deletion and rollback. Before rotating a key, drain pending runs, retain the old key with restricted recovery access and start a separate journal. Existing plaintext journals are never automatically converted. Finish V1.3 runs in their original profile. Regenerate release evidence for the secure configuration.

The audit sink records authorization and outcome events with a shared trace, timestamp, tenant, action and pseudonymous subject. Invalid tokens have no subject. Limit access and export to a retention-controlled sink. No built-in tamper-proof archive is provided. If a response is lost after external dispatch, inspect status and reconcile side effects before retrying.
