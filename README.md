# AI Trust Framework 2.4

AI Trust Framework is a Python 3.11+ reference implementation for adding evidence-backed answers, read-only tools and release reviews to an existing product. The default demo uses local JSON and returns matching passages verbatim. It makes no model calls and requires no account, installation or API key.

**Author’s note** — I developed this project independently, in my personal capacity, as part of my ongoing exploration of responsible AI engineering. The views expressed here are my own.

## Why a score of 98.425/100 still blocked the demo release

The [sample validation experiment](docs/centre.md) uses ten test cases and four synthetic confidence labels. All five areas passed their thresholds. The aggregate score describes this exercise only. It does not measure a production model’s accuracy.

The release review separately checks for required evidence. The sample intentionally leaves controls unresolved across all six gates, so the framework reports `ready: false` even with a high score. A team must connect the review to its deployment pipeline to enforce that decision.

To reproduce the result, run these commands from the repository root in a Python 3.11+ virtual environment.

```sh
python -m pip install ".[centre]"
mkdir -p runtime
python -m aitrust validate --release demo --report runtime/demo.json
```

Expect exit code `1` for this blocked review. Inspect `score`, `areas`, `ready` and `review.gates` in `runtime/demo.json`.

## Version 2.4 unified workspace and guided demo

[Demo guide](docs/demo.md) · [Enterprise setup](docs/enterprise.md)

For a one-click local demonstration, open `demo/index.html` from the checked-out repository and select **Take tour**. No installation, credentials or network access are required. The three sample apps use local keyword matching and synthetic data.

The authenticated enterprise console now groups Overview, Application builder, Marketplace, Trust Centre, FinOps, Access & keys and Customer portal in a responsive sidebar. V2.4 requires no new schema migration from V2.3.

## Version 2.3 visual application builder

[Build, test and release an application](docs/builder.md) · [Trust Centre](docs/centre.md) · [Enterprise console](docs/enterprise.md)

Open **Application builder** in a workflow-enabled workspace. Arrange approved agents, version prompts, select knowledge sources and try saved revisions in the playground. Publish or roll back only after a matching Trust Centre review passes.

Back up PostgreSQL and run `python -m aitrust.enterprise init` with schema privileges before upgrading. Existing applications and API routes continue to work independently of the new application endpoint.

## Version 2.2 plugin marketplace

[Marketplace guide](docs/marketplace.md) · [Python SDK](aitrust/marketplace.py) · [Example releases](examples/marketplace)

Workspace admins can install approved models, retrieval presets, citation formats and agent workflows. Operators control publication, withdrawal and subscription eligibility. Installations are pinned to exact versions.

Back up PostgreSQL and run `python -m aitrust.enterprise init` with schema privileges before deploying V2.2. Existing workspaces start with no installed plugins.

## Version 2.1 customer portal

[Customer setup and billing contract](docs/customers.md)

Workspace admins can register a customer name, try Professional, open hosted checkout, download paid invoice records and read notifications. Operators can review workspace status, usage and gross payments by currency.

Back up PostgreSQL and run `python -m aitrust.enterprise init` with schema privileges before deploying V2.1. Trials and checkout default to off.

## Version 2.0 workspace editions

[Upgrade and commercial integration guide](docs/commercial.md) · [Enterprise setup](docs/enterprise.md) · [Release workflow](.github/workflows/delivery.yml)

Community, Professional and Enterprise share one installation. Administrators can review trust checks and usage, manage keys and members, and download workspace evidence. Optional features include branded OIDC sign-in, self-service onboarding, signed subscriptions and daily metering.

**Upgrading from V1.9** Back up PostgreSQL and run the enterprise `init` migration before starting V2.0. Existing plans keep their limits. Enable strict licensing only after applying grants.

## Version 1.9 developer experience

[Developer guide](docs/developer.md) · [Python SDK](aitrust/client.py) · [TypeScript SDK](sdk/typescript) · [Product templates](examples/integrations)

Install with `python -m pip install ".[developer]"` and `npm install --prefix developer --ignore-scripts`. Run `python -m aitrust.developer` and open [the local portal](http://127.0.0.1:8092/) to try validated streaming and Swagger UI with sample data.

## Version 1.8 enterprise workspaces

[Administration guide](docs/enterprise.md) · [Enterprise profile](config/enterprise.toml) · [Kubernetes overlay](deploy/chart/enterprise.yaml)

Use the optional FastAPI and React console to manage workspace roles and service keys. PostgreSQL shares plan limits, spending reservations and encrypted workflow checkpoints across workers. The single-tenant entry points remain available.

## Version 1.7 infrastructure and delivery

[Deployment and rollback](docs/deployment.md) · [Helm chart](deploy/chart) · [Terraform](deploy/terraform) · [Argo CD](deploy/argocd)

Build locally with Docker Compose or deploy a reviewed image digest to an existing Kubernetes cluster. CI exercises image checks and rollback in a disposable cluster. Registry publication is a separate manual workflow.

## Version 1.6 operations and AI FinOps

[Operations guide](docs/operations.md) · [Telemetry profile](config/operations.toml) · [Grafana dashboard](monitoring/operations.json)

Run `python -m aitrust operations` for latency, outcomes and estimated managed-provider costs from the audit history. Enable the optional operations profile for live metrics. Configure daily USD reservations, distributed traces, Langfuse and alert webhooks independently.

## Version 1.5 unified validation and AI Trust Centre

[Quick start and release guide](docs/centre.md) · [Validation suite](trust/suite.json) · [Dashboard](dashboard)

Run `python -m pip install ".[centre]"` and `python -m aitrust validate --release demo --report runtime/demo.json`. The sample intentionally blocks release. Install the UI with `npm install --prefix dashboard --ignore-scripts` and run `python -m aitrust centre runtime/demo.json` to inspect the five scores and six evidence gates.

## Version 1.4 security and privacy

[Security guide](docs/security.md) · [Secure profile](config/secure.toml) · [OPA policy](trust/access.rego)

Install with `python -m pip install ".[security]"` and try `python -m examples.secure`. The secure profile verifies OAuth2 JWT access tokens, checks tenant and role, masks email addresses, encrypts workflow state and logs authorization decisions. Configure Vault, Presidio and OPA separately as needed. Existing profiles keep their previous behavior.

## Version 1.3 agent workflows

[Workflow guide](docs/agents.md) · [Support example](workflows/support.toml) · [Connector templates](workflows/enterprise.example.toml)

```sh
python -m aitrust --config config/agents.toml workflow start shipping --actor operator
```

Use native or LangGraph execution, register local agents and compose ordered handoffs. Explicit MCP, A2A, OpenAPI and webhook steps pause for a separate review decision. Run only from a trusted host. The offline profile accepts operator-supplied identity labels and stores plaintext checkpoints. Reassess release fingerprints after upgrading.

## Version 1.2 knowledge and memory

[Ingestion and retrieval guide](docs/knowledge.md) · [Indexed profile](config/knowledge.toml) · [Knowledge adapters](aitrust/knowledge)

```sh
python -m aitrust --config config/knowledge.toml ingest
python -m aitrust --config config/knowledge.toml ask "shipping" --session example
python -m aitrust --config config/knowledge.toml evaluate
```

The sample uses offline word hashing and SQLite. Trained embeddings, document parsers and additional databases are opt-in. Assign each tenant its own trusted configuration and source. Reassess release fingerprints after upgrading.

## Version 1.1 gateway

[Provider setup and routing guide](docs/gateway.md) · [TOML provider templates](config/providers.example.toml) · [Local Ollama profile](config/ollama.toml)

Configure priority, round-robin or cost routing. Each managed attempt goes through the call budget and generates usage metadata. Run `python -m aitrust usage` for local estimates. The default remains offline. Recreate release evidence fingerprints when upgrading configurations.

## Modular integration

Inspect the [15 interchangeable modules](aitrust/modules), their [call signatures](docs/coverage.md) and the [Trust Centre control mapping](trust/modules.json). Each adapter can be replaced in application code. A TOML overlay selects registered adapters.

```sh
python -m aitrust modules
python -m aitrust evaluate
python -m aitrust --config config/strict.toml ask "shipping"
python -m aitrust --config config/strict.toml evaluate
```

The strict example runs locally, uses SQLite and supplies numbered source references. The included four-case evaluation is a smoke test. See [release review](docs/assurance.md) for the profile fingerprint required when migrating evidence from 0.1.

## First run

From the repository root, using Python 3.11 or newer:

```sh
python -m aitrust check
python -m aitrust ask "How long are returns accepted?"
python -m aitrust ask "shipping" --tool lookup
python -m unittest discover -s tests -v
python -m examples.custom
```

The first question should return the 14-day demo policy and source ID `returns`. An unrelated question such as `zebra` returns `abstain`. Source IDs identify retrieved records. They do not establish that a generated answer is true.

## Embed in a product

```python
from aitrust import Engine, load

app = Engine(load())
result = app.run("How long does shipping take?")
if result["status"] == "ok":
    print(result["answer"], result["sources"])
else:
    print("Route to a reviewer", result["trace"])
```

Use one long-lived instance per application worker. To import from another repository, install with `python -m pip install -e .` and pass the absolute project directory to `load(root=...)`. The project owns its data and configuration outside the package.

## Repository guide

| Directory | What to customize |
|---|---|
| aitrust/ | Engine, CLI, HTTP handler, provider registry and release checks |
| config/ | Default settings, provider and container overlays |
| knowledge/ | Replace demo passages with reviewed records |
| trust/ | Five pillars, 30 control IDs and six gate assignments |
| templates/ | Asset inventory, risk register and release evidence |
| examples/ | Working model, search and tool extensions |
| tests/ | Offline tests and mocked provider contract |
| docs/ | [Integration instructions](docs/integration.md), [assurance](docs/assurance.md) and [15-area coverage](docs/coverage.md) |
| scripts/ | Private GitHub publishing helper |
| .github/workflows/ | Python test matrix for pushes and pull requests |

## Serve locally

```sh
export AI_API_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python -m aitrust serve
```

Alternatively run `docker compose up --build` with the token exported. Send a request from a client with the same token set:

```sh
curl http://127.0.0.1:8080/v1/ask \
  -H "Authorization: Bearer $AI_API_TOKEN" \
  -H 'Content-Type: application/json' -d '{"question":"shipping"}'
```

The single-threaded HTTP adapter is for local development. Keep the port private. Before production, provide a hardened web server, TLS, identity and tenant controls, rate limiting, shared quotas, redaction and incident response. Only use reviewed, non-sensitive demo data until these controls exist.

## Release review

Copy `templates/evidence.json` to the ignored runtime directory, fill in the release identifier, the fingerprint from `python -m aitrust modules` and the reviewed assessments. Run the gate from the repository root:

```sh
mkdir -p runtime
cp templates/evidence.json runtime/evidence.json
python -m aitrust gate runtime/evidence.json --release v1.0.0
```

An untouched template deliberately fails. A valid release ID with incomplete assessments produces blocking control IDs. CI runs tests only. Wire the gate to your protected release process using evidence from a trusted source.

## Distribution

This repository is public for technical review and feedback. No open-source license has been selected. Review dependencies and distribution rights before sharing commercially.
