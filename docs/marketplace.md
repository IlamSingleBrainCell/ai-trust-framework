# V2.2 plugin marketplace

## Upgrade and first installation

Back up PostgreSQL and pause writes. Follow [enterprise setup](enterprise.md) and run the migration with schema privileges before deploying the new API and dashboard together.

```sh
python -m aitrust.enterprise --config config/local-enterprise.toml init
python -m aitrust.enterprise --config config/local-enterprise.toml catalog
```

The repeatable migration adds at_catalog and at_spaces.plugins. It seeds five releases, preserves withdrawn flags and leaves existing workspaces unchanged. The runtime role needs SELECT on at_catalog and UPDATE on at_spaces.plugins and version alongside existing workspace permissions. Reserve catalog inserts and updates for operators. All replicas must use the same approved host configuration.

Open a workspace as an administrator. Choose **Browse plugins**, select **Install** on citations and ask a question that has supporting evidence. The response now includes numbered citations. Use **Remove** to restore the original presentation. Installation changes the workspace version and trust fingerprint. Run workspace validation again before using new results for release decisions. Pending approvals bound to the previous fingerprint may expire.

| Included release | Minimum plan | Effect |
|---|---|---|
| citations | Community | Numbered source references |
| similarity | Community | Jaccard retrieval |
| first-passage | Community | First matching local passage |
| reviewed-answer | Professional | Research and review with citations |
| support-reply | Professional | Research, review and compose with citations |

## Author a release

A plugin is a JSON declaration of approved behavior. Third parties can submit manifests for review. Only the trusted operator publishes them. The service never imports vendor code or accepts installation URLs. New executable handlers require a separate host code review and deployment.

```python
import json
from pathlib import Path
from aitrust.marketplace import plugin

release = plugin("enterprise-review", "1.0.0",
                 "Review the most similar passages and include numbered references.",
                 "workflow", "reviewed", tier="enterprise",
                 requires={"similarity": "1.0.0", "citations": "1.0.0"})
Path("review.json").write_text(json.dumps(release, indent=2), encoding="utf-8")
```

IDs use lowercase letters, digits, underscores and hyphens, starting with a letter or digit, up to 64 characters. Use exact numeric major.minor.patch versions. Keep manifests under 16 KiB. Use a short printable public description. Never include credentials or private endpoints.

| Kind | Allowed adapter | Host constraint |
|---|---|---|
| model | extractive or first | Local model deployments |
| route | An approved routing ID | Managed gateway with the route already configured and priced |
| retrieval | keyword or jaccard | Workspace knowledge only |
| experience | plain or numbered | Uses the existing output policy |
| workflow | reviewed or support | Professional or Enterprise, local workflow and permitted agents |

A route selects one existing provider and removes other fallback routes for that workspace. Configure [gateway routes](gateway.md), prices and remote limits first. Review data residency and model permissions before publishing. Workflow templates cannot add connectors, bypass approval steps in a connector plan or expand the host's agent allowlist. Workflow users still need the operator role.

## Operator review and rollback

Inspect descriptions, editions, route permissions, agent sequence and dependency versions. Test against a disposable workspace before production publication. Run from the repository root with the same configuration as the service.

```sh
python -m aitrust.enterprise --config config/local-enterprise.toml publish-plugin examples/marketplace/enterprise-review.json
python -m aitrust.enterprise catalog
python -m aitrust.enterprise withdraw-plugin enterprise-review@1.0.0
python -m aitrust.enterprise restore-plugin enterprise-review@1.0.0
```

For a managed deployment with a route named primary, see [primary.json](../examples/marketplace/primary.json). The default local deployment rejects it. Withdraw incompatible releases before removing a host route or changing workflow permissions. If a stale release prevents workspace startup, withdraw it with the operator CLI and remove the workspace pin.

Versions are immutable through the CLI. Publish dependencies first. The resolver rejects cycles, missing pins, multiple versions of one ID and competing providers for the same capability. Model and route share one slot. The parent edition must cover every dependency. Installing a new version of the same ID replaces its direct pin atomically. Switch back to an earlier available version to roll back. No automatic updates occur.

Removing a root drops dependencies no longer needed by another root or a direct pin. A withdrawn dependency disables affected roots on subsequent requests. Restoring it restores eligible pins. In-flight requests may finish. Do not delete catalog rows. To roll back to V2.1, stop traffic and review affected workspaces first. Older services ignore pins.

## Access and subscription model

The marketplace uses [edition entitlements](commercial.md) and [hosted checkout](customers.md). Professional trials include Professional plugins while workflows are enabled. A downgrade deactivates releases above the new tier without deleting pins. Expired or suspended workspace access remains blocked. The operator catalog reports direct installation counts by stored plan, including inactive pins. Use the customer report for actual payments. Pricing is bundled into subscriptions. There are no per-plugin charges, vendor payouts or public listings.

All marketplace API routes require a signed admin token and current workspace membership. Service keys cannot administer plugins.

| Method | Path | Purpose |
|---|---|---|
| GET | /admin/{workspace}/plugins | View availability, pins and active status |
| POST | /admin/{workspace}/plugins/install/{id}@{version} | Install or switch an exact release |
| POST | /admin/{workspace}/plugins/remove/{id}@{version} | Remove a direct pin |

Successful changes are logged in workspace history. Repeating the current install leaves the version unchanged. A conflict returns 400. A missing entitlement returns 403. Refresh the marketplace after other administrators change workspace settings.
