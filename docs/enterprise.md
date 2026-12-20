# V1.8 enterprise workspaces

The enterprise API is a separate FastAPI entry point. Existing single-tenant CLI, HTTP and SQLite deployments keep their behavior. Each workspace belongs to one organization and has a globally unique identifier. Organizations group workspaces without granting access across them. Tenant access is enforced by the application using workspace-scoped PostgreSQL queries. The service database role can read all tenants. For stronger isolation, use separate deployments, databases and keys.

## Provision a workspace

From a repository checkout, install Python 3.11+ dependencies and local React assets. Use a dedicated PostgreSQL database. Supply AITRUST_ENTERPRISE_DSN through a secret manager. Require TLS with server verification outside a trusted local environment.

```sh
python -m pip install '.[enterprise,centre]'
npm install --prefix dashboard --ignore-scripts
cp config/enterprise.toml config/local-enterprise.toml
```

Set the exact issuer and audience in the copied file **before creating members**. Follow the [secure profile guide](security.md) to provision AITRUST_PUBLIC_KEY and a stable AITRUST_CHECKPOINT_KEY or Vault endpoint. All replicas must agree on the issuer, checkpoint key, plans and application configuration. Never expose database credentials or the provisioning CLI to tenants.

```sh
python -m aitrust.enterprise --config config/local-enterprise.toml init
python -m aitrust.enterprise --config config/local-enterprise.toml create support-east \
  --org example --admin "$ADMIN_SUBJECT" --source knowledge/sample.json --plan team
python -m aitrust.enterprise --config config/local-enterprise.toml serve
```

The init command creates tables and seeds plans if absent. Run it once with schema privileges. Use a separate runtime role with read access to plans and workspaces and only the necessary permissions on membership, keys, usage, history, scores and workflow tables. The create command copies validated JSON records into PostgreSQL. Store sensitive data only in an approved encrypted database with protected backups. The sample is for local testing. This release supports keyword and Jaccard retrieval in enterprise mode. Existing indexes, local journals, API tokens and budgets are never silently migrated.

## Manage access

Open [the local admin console](http://127.0.0.1:8091/) and enter the workspace ID and an administrator's OAuth2 access token. A token must have the expected RS256 signature, at+jwt header type, issuer, audience, expiry, issue time, subject, workspace tenant and roles array. The initial subject receives only the admin membership. Role grants must appear in both the token and the membership. Users can have different memberships in different workspaces. The dashboard keeps the token in memory. Sign out after use.

| Role | Workspace permissions |
| --- | --- |
| admin | View usage and trust, manage other members and issue, rotate or revoke service keys |
| user | Ask a question |
| operator | Request an allowed tool or start a workflow |
| reviewer | Inspect a run and approve or reject a pending action as an independent subject |

Use the subject from the identity provider to set a member's complete role list. A pseudonymous identifier is displayed in the console. Administrators cannot change their own membership. Provision at least two administrators for recovery. Removing membership blocks subsequent requests. In-flight operations can still finish. Workspace service keys are independent of their creator. Only their digests are stored. Save each new secret immediately. They authorize ask without tools and cannot manage access or review workflows.

## Plan limits

| Seed plan | Daily requests | Daily managed spend | Workflows | Service keys |
| --- | ---: | ---: | --- | --- |
| starter | 100 | $0 | Off | Off |
| team | 1,000 | $5 | On | On |
| enterprise | 10,000 | $50 | On | On |

These are illustrative allowances. Subscription invoicing, payment collection and identity-provider provisioning remain external. Trusted operators can set different allowances in at_plans. The daily_micros field uses millionths of a US dollar.

```sh
python -m aitrust.enterprise --config config/local-enterprise.toml configure support-east --plan enterprise
python -m aitrust.enterprise --config config/local-enterprise.toml configure support-east --plan team --suspend
```

Omit the suspend flag to reactivate. Suspension or a move to a plan without keys revokes existing service keys. Changing configuration increments the workspace version, invalidating prior trust results and pending approvals. Complete or reconcile active workflows first.

Each authorized ask, tool or start request consumes one unit before execution, including failed or blocked requests. The API returns HTTP 429 when the shared daily quota is exhausted. Status and review calls do not consume request units. Per-process count limits still apply. Managed providers require both prices per route and a positive remote call allowance. PostgreSQL reserves projected costs before every attempt, including retries, and reconciles against known usage. Unknown attempts retain their reservation. The UTC budget, usage and encrypted workflow state are shared across replicas. The [estimation limits](operations.md) still apply. Use provider-side limits. The local daily_budget_usd setting must remain empty.

## API and reporting

See the [developer guide](developer.md) for SDKs, streaming and the workspace OpenAPI schema.

Use an Authorization bearer header. A workspace token's tenant must match the route. Clients cannot supply a separate actor or reviewer.

```sh
curl -fsS -H "Authorization: Bearer $WORKSPACE_TOKEN" -H 'Content-Type: application/json' \
  -d '{"question":"shipping"}' http://127.0.0.1:8091/v1/support-east/ask
```

| Method and path | Payload |
| --- | --- |
| GET /admin/{workspace} | Current usage, plan, members, key metadata and matching trust summary |
| PUT /admin/{workspace}/members | subject and roles array |
| DELETE /admin/{workspace}/members/{actor} | Pseudonymous member ID in path |
| POST /admin/{workspace}/keys/issue | No body |
| POST /admin/{workspace}/keys/rotate or revoke | key_id query parameter |
| POST /v1/{workspace}/ask | question and optional tool |
| POST /v1/{workspace}/start | question |
| POST /v1/{workspace}/status | run_id |
| POST /v1/{workspace}/approve or reject | run_id and approval_id |

Run validation with the trusted CLI. Only a summary matching the current workspace profile appears in the console. The demo intentionally returns exit code 1. A synthetic score cannot authorize release. Evaluation uses the workspace model budget and skips the public request quota.

```sh
python -m aitrust.enterprise --config config/local-enterprise.toml validate support-east \
  --release demo --suite trust/suite.json
```

## Deployment and checks

Use [the enterprise Helm overlay](../deploy/chart/enterprise.yaml) in place of the single-worker production overlay. Set the verified image digest, HTTPS issuer, audience and pull secret as described in the [deployment guide](deployment.md). Create ai-trust-enterprise with database, JWT and checkpoint credentials and initialize the database before starting replicas. The image bundles the admin UI and runtime. Run the heavier validation job from a checkout with the centre extra installed. Set an ingress request size limit, TLS, rate limits and private administrator access. Liveness and database readiness are exposed at /livez and /readyz.

CI runs the tenant tests against disposable PostgreSQL and drives Chrome through the console. To reproduce them on a disposable database only, install httpx and playwright, install Google Chrome, set AITRUST_ENTERPRISE_TESTS=1 and run `python -m unittest discover -s tests -p test_enterprise.py -v`. Test fixtures create random workspaces. Never point the integration tests at production.
