# V2.1 customer portal

## Rollout

Follow [workspace setup](enterprise.md) and [commercial configuration](commercial.md). Back up PostgreSQL, pause writes and run the migration with schema privileges before upgrading all replicas.

```sh
python -m aitrust.enterprise --config config/local-enterprise.toml init
python -m aitrust.enterprise --config config/local-enterprise.toml serve
```

The migration is repeatable. It adds customer_name and trial_until to at_spaces, plus at_invoices and at_notices. Preserve V2.0 permissions and allow the service to read and insert both new tables, update at_notices.seen, use the notice ID sequence, and update customer_name, trial_until and version. Keep reporting and provisioning credentials on trusted hosts. Disable new trials and checkout before rollback. Outstanding payments still need reconciliation.

## Register and use the portal

1. Set AITRUST_ONBOARDING=1 and issue the founder an access token with a unique tenant and admin, provision and user claims. Registration uses the existing identity provider. No passwords are stored.
2. Enter the workspace ID, token and optional customer name and choose **Create Community workspace**. POST /onboard accepts an optional JSON body such as `{"name":"Example Studio"}`. The signed tenant determines the workspace.
3. Choose **Customer portal** to view the subscription, last 50 paid invoice records and latest 30 notifications. Each record downloads as JSON. Marking a message read updates the shared workspace inbox.
4. Paid expiry leaves the portal accessible for renewal. Suspension blocks both the portal and workspace. Every customer route requires a matching signed admin token and current workspace admin membership. Service keys cannot access billing.

| Method | Endpoint | Effect |
|---|---|---|
| GET | /customer/{workspace} | Read the portal |
| POST | /customer/{workspace}/trial | Activate a trial once |
| POST | /customer/{workspace}/checkout/{plan} | Create or retrieve a hosted session for team or enterprise |
| POST | /customer/{workspace}/read/{notice} | Mark one workspace notification read |

## Trials

AITRUST_TRIAL_DAYS defaults to 0. Set an integer from 1 through 90 on all replicas to allow one trial per unmanaged Community workspace. Trial users receive Professional request and model budgets and workflow access. Service keys remain disabled. Configure provider spending limits before offering trials. PostgreSQL time determines eligibility on each request. Expiry restores Community access without a scheduler or charge. Existing usage counts toward daily limits. A signed subscription supersedes a trial. Disabling new trials leaves existing trials running.

## Hosted checkout and invoices

Supply three settings on the service through protected configuration.

| Setting | Example or purpose |
|---|---|
| AITRUST_CHECKOUT_URL | https://adapter.example/sessions |
| AITRUST_CHECKOUT_ORIGIN | https://pay.example |
| AITRUST_CHECKOUT_TOKEN | Secret for server-to-server authentication |

The framework posts to the adapter using a bearer token and an Idempotency-Key formed from workspace, requested plan and current revision separated by colons. Use HTTPS in production. Only loopback test adapters can use HTTP. A sample request follows.

```json
{"workspace":"studio","organization":"example","plan":"team","revision":0}
```

The adapter maps the authenticated organization and workspace to the provider account, applies server-side pricing, validates plan transitions and handles stale sessions. Reuse an active session for retries. Return HTTP 200 within five seconds with a JSON object such as `{"url":"https://pay.example/session/123"}`. Only the configured HTTPS origin is accepted. Show the price and terms at hosted checkout. Never collect card details in the framework.

After provider-side confirmation, verify the payment event in the adapter and issue a [signed subscription grant](commercial.md#subscription-adapter) with an increasing workspace revision. Include this optional claim for each settled invoice.

```json
{"invoice":{"number":"INV-2026-001","currency":"USD","amount_minor":12500}}
```

Use unique invoice numbers per workspace, three uppercase currency letters and nonnegative integer minor units. The adapter must verify the currency, amount, provider account and settlement status. Deliver events in revision order. The server records the paid invoice, updates access and creates notifications in one transaction. An identical current grant is idempotent. A reused invoice number on a new revision rejects the update. A return URL alone never changes entitlements. Grants without invoices remain valid for renewals without charges, cancellations and V2.0 integrations.

The provider owns payment collection, issuing tax invoices, refunds and dispute handling. The portal stores paid records only. Retain original documents with the provider. Reconcile missed or out-of-order events before relying on totals.

## Platform operations

```sh
python -m aitrust.enterprise customers
python -m aitrust.enterprise notify studio "Your renewal is due next week."
python -m aitrust.enterprise configure studio --plan team --suspend
python -m aitrust.enterprise configure studio --plan team
```

Use the stored plan for suspension and resumption. Suspension revokes existing service keys. The operator report includes stored workspace plans and expiry dates, 30 UTC calendar days of request and token counts including today, and lifetime gross paid amounts per currency. It does not subtract refunds or calculate recurring revenue. Protect this cross-customer output. Notifications are plain text inside the portal. No email service is required.

## Verification

The enterprise CI job starts disposable PostgreSQL and Chromium. It races two trial requests, checks expiry and isolation, tests blocked redirects and invalid invoices, and uses a loopback checkout adapter plus an ephemeral test signer to verify settlement replay and JSON download. Run the same test suite only against a disposable database with AITRUST_ENTERPRISE_TESTS=1. Verify your adapter independently in the payment provider's sandbox before enabling checkout.
