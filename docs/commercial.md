# V2.0 workspace editions

## Upgrade a V1.9 installation

Back up the database, pause writes and follow [enterprise setup](enterprise.md) for Python dependencies, dashboard assets and trusted issuer settings. With schema privileges, run the following before starting the new service.

```sh
python -m aitrust.enterprise --config config/local-enterprise.toml init
python -m aitrust.enterprise --config config/local-enterprise.toml serve
```

The migration adds subscription revision, event ID and expiry to workspaces and a receipt timestamp to daily usage. Repeating it preserves plan customizations. Use a runtime database role with scoped update permissions for the subscription columns, plan and version if accepting grants. Onboarding also needs workspace and membership inserts. Only the meter worker needs to update reported_at. Keep the CLI and database off the public network.

| Edition | Plan in API | Default requests per UTC day | Default daily model budget | Workflows and service keys |
|---|---|---:|---:|---|
| Community | starter | 100 | $0 | Disabled |
| Professional | team | 1,000 | $5 | Enabled |
| Enterprise | enterprise | 10,000 | $50 | Enabled |

These are seeded operational limits. Set customer prices, invoices, taxes and commercial terms in your billing system. A rollback to V1.9 would bypass license enforcement. Keep traffic stopped until a compatible enforcement mechanism is available.

## Branded console and sign-in

Set AITRUST_BRAND and AITRUST_ACCENT (six-digit hex with #) per deployment. The public /console-settings route exposes display settings and public sign-in configuration. Keep secrets out of these fields.

For optional single sign-on register a public browser client with the configured issuer. Enable authorization code flow with PKCE, allow the exact HTTPS console origin plus trailing slash as redirect URI, and enable CORS for discovery and token exchange from that origin. Keep discovery and token endpoints on the issuer origin. Set AITRUST_OIDC_CLIENT_ID and any required AITRUST_OIDC_SCOPE including openid. Configure the provider to issue [compatible RS256 access tokens](security.md) with the expected audience, tenant and roles. The service checks the token and database membership on each request. Signing out clears console state locally. Provider sessions remain active. Avoid logging callback query strings or authorization headers.

Set AITRUST_ONBOARDING=1 to expose workspace creation. Give only approved founders both admin and provision in the signed token and assign a unique tenant before issuance. Include user to allow questions. Using that bearer token, POST /onboard creates a Community workspace using the tenant claim as its ID and the founder's issuer-scoped actor digest as organization. The console shows this digest for billing. An existing tenant returns 409. Use the operator CLI for custom knowledge at creation or an existing organization.

## Subscription adapter

Use a billing-side signer isolated from the API. Configure the service with AITRUST_LICENSE_ISSUER and AITRUST_LICENSE_PUBLIC_KEY (PEM RSA, at least 2048 bits, separate from the access key). The service never needs the signing key. After verifying a provider event, the adapter sends POST /subscriptions with the signed grant as a Bearer token over TLS. Restrict this endpoint to the adapter at ingress.

Example adapter code using PyJWT and a private key supplied by a trusted signer follows.

```python
import time
import jwt

def grant(key, workspace, organization, revision, event_id, plan, expires):
    return jwt.encode(
        dict(iss="billing", aud="aitrust-subscriptions", sub=workspace,
             org=organization, revision=revision, jti=event_id, plan=plan,
             iat=int(time.time()), exp=expires),
        key, algorithm="RS256", headers={"typ":"aitrust-license+jwt"})
```

Use issuer billing for this example. Use integer UTC epoch seconds and a unique event ID with increasing positive revisions per workspace. Retry the identical event if delivery is uncertain. Matching latest revision and ID returns duplicate. Older or conflicting revisions return 403. Send a higher revision for renewals or a starter grant to cancel and revoke keys. The starter grant must be valid on arrival. Community access then has no expiry. Expired paid grants block workspace access until a valid update arrives. Subscription changes preserve suspension. Use configure with the current plan to suspend or resume a managed workspace.

Existing workspaces remain operator-managed until the first grant. To require grants for all paid workspaces, provision them first, then set AITRUST_REQUIRE_LICENSE=1 on every replica. Revalidate after a plan change.

## Metering and reconciliation

Authorized asks, tool calls and workflow starts count even if execution fails. Schedule the worker after the UTC day closes and prior transactions settle. Preview a completed day with activity before explicitly sending it.

```sh
python -m aitrust.enterprise meter support-east --day 2026-12-01
python -m aitrust.enterprise meter support-east --day 2026-12-01 --send
```

Set AITRUST_METER_URL to your HTTPS adapter and AITRUST_METER_TOKEN only on the worker. It posts workspace, day and requests as JSON with bearer authentication and Idempotency-Key requests-{workspace}-{day}. Persist this key at the receiver and acknowledge durable acceptance with 200, 201 or 204. Repeated runs skip acknowledged rows. Retry failures with the same command. Reconcile late activity and adjustments separately before invoicing.

## Evidence and verification

The console shows the latest matching Trust Centre report, release gates and seven active UTC days of usage. Admins can download GET /admin/{workspace}/evidence for up to 1,000 recent events, ten matching validation summaries and 31 usage days. The export includes actor hashes and trace identifiers. Restrict access and retention. It excludes prompts, documents and service keys. Archive full validation reports separately for long-term audit needs.

Framework CI uses disposable PostgreSQL and Chrome for access, download, OIDC redirect, retry, outage and concurrent read tests. The p95 check covers 20 local reads with four workers and a ten-second regression ceiling. Benchmark production workloads separately.

## Distribution

Delivery checks build the wheel, source archive, npm SDK and container. Download checked-packages to inspect SHA256SUMS. Use a repository checkout or image for configuration and dashboard resources. The Python distribution contains library code.

For publication protect the release environment with required reviewers. Follow the existing GHCR signing procedure and dispatch Delivery checks on main with the exact reviewed SHA. Leave publish_packages off for image-only publication. To opt in, configure release variables PYTHON_REGISTRY_URL and NPM_REGISTRY_URL (HTTPS endpoints with trailing slash) and scoped PYPI_TOKEN and NPM_TOKEN secrets. Confirm registry privacy and namespace ownership first. The Python target controls visibility. npm uses restricted access. The workflow publishes sequentially after GHCR verification. If publication is partial, inspect registry versions and checksums before retrying individual missing artifacts.
