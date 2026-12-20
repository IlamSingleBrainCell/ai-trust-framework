# Visual AI Application Builder · V2.3

Each workflow-enabled workspace has one application, immutable saved revisions and one optional live revision. Publishing changes the workspace's application endpoint. It leaves the existing ask, stream and workflow endpoints alone.

## Upgrade

1. Back up PostgreSQL and pause writes. Follow [enterprise setup](enterprise.md) with Python 3.11+, the enterprise and centre extras, and local dashboard assets.
2. Run the migration with schema privileges before starting the new API and console together.

```sh
python -m pip install '.[enterprise,centre]'
npm install --prefix dashboard --ignore-scripts
python -m aitrust.enterprise --config config/local-enterprise.toml init
python -m aitrust.enterprise --config config/local-enterprise.toml serve
```

The repeatable migration creates at_apps, indexes matching validation reports and adds live_app and app_generation to at_spaces. Existing workspaces start unpublished. Give the service SELECT and INSERT on at_apps and UPDATE on the two new workspace columns. Keep revisions append-only. Reserve writes to at_scores for the trusted validation role. Protect prompts and source identifiers in database backups. Keep secrets out of prompts.

## Build and test

Open the [local administration console](http://127.0.0.1:8091/) with a signed workspace admin token. Choose **Application builder** on a Professional or Enterprise workspace with workflows enabled, including eligible trials. Use the standard local agent plan. Connector plans are excluded to preserve existing approval requirements.

1. Name the application. **Use workspace template** loads the current agent sequence, including any active [marketplace workflow](marketplace.md). The workspace model, routing, citation format, retrieval method and security policies still apply.
2. Select the workspace document IDs to search and set the maximum passages per request. The limit cannot exceed the host setting. Document ingestion remains an operator task.
3. Drag steps or use the move buttons. Keep Research immediately before Review. Optionally add Compose to produce a support reply. The host must permit each agent.
4. Add prompts before Research to transform the search question or after Review to format the result. Each prompt has exactly one literal `{input}` slot. For example, `Delivery question — {input}` adds context and `Help desk reply — {input}` adds a heading. Templates cannot execute code. The maximum is eight total steps, subject to the host limit.
5. Choose **Save revision**. A concurrent edit returns HTTP 409. Copy any unsaved text before reopening. Choose an older revision to inspect it or save edits as a new revision.
6. Enter a test question and choose **Run preview**. The playground runs only saved revisions. With the sample data, try `shipping`, `zebra` and `demo-forbidden`. A managed model preview requires both admin and operator permissions, can transmit selected passages and can incur charges.

The playground and demo checks each count as one workspace API request. Engine calls also count toward process limits. Published calls use the operator role and the start action. If OPA is configured, explicitly authorize the preview action for eligible workspace administrators. The example policy is restrictive. No external tool or connector execution is exposed in this editor.

## Trust Centre and release

**Run demo checks** runs the bundled five-area suite on a local model and shows the six release gates. Its sample answers are plain passages. A workflow that appends sources or formats replies can fail those exact comparisons. This diagnostic never grants approval or overwrites the operator's report. For managed models run evaluations from the trusted CLI.

Prepare an independently reviewed suite for the selected sources with expected **final** answers, including formatting and source lines. Follow the [Trust Centre guide](centre.md) for scenario coverage, calibration labels and evidence. Run the following commands from a trusted operator checkout using the same configuration as the service. Replace the example workspace, revision, suite and release label.

```sh
python -m aitrust.enterprise --config config/local-enterprise.toml validate support-east \
  --app-revision 1 --release support-r1 --suite runtime/reviewed-suite.json
```

Without supporting evidence the evaluation should exit 1 and print the fingerprint, suite digest and outstanding controls. Verify the fingerprint against **Validation details**. Have reviewers assess the controls and supply their evidence. Never treat sample answers or synthetic evidence as production approval.

```sh
python -m aitrust.enterprise --config config/local-enterprise.toml validate support-east \
  --app-revision 1 --release support-r1 --suite runtime/reviewed-suite.json \
  --evidence runtime/support-r1-evidence.json
```

Choose **Refresh approval**. The latest matching operator report must be ready and non-demo. Click **Publish revision** and confirm. To roll back, select an earlier approved revision and confirm its release. **Unpublish** takes the endpoint offline. Release requests carry the last observed generation to prevent overwriting another admin's change.

A newly saved draft leaves live traffic on its existing revision. Live requests check the current fingerprint and report again. Plugin updates, plan changes, new knowledge, configuration drift or a subsequent failing review can block execution. Revalidate before resuming. To revert the service to V2.2, unpublish first and keep the new tables for recovery.

## API

Prefix the first six routes with `/admin/{workspace}/builder`. Authenticate with the workspace bearer token. The operator endpoint uses its own full path.

| Method | Route | Purpose |
|---|---|---|
| GET | Base path | Revision history, current release, templates, plugins and source IDs |
| POST | Base path | Save the next revision with parent and spec |
| GET | /{revision} | Read the saved definition, fingerprint and operator report |
| POST | /{revision}/preview | Execute a saved draft with a question |
| POST | /{revision}/check | Run local demo validation |
| POST | /release | Set revision with generation, or use revision 0 to unpublish |
| POST | /v1/{workspace}/application/run | Run the approved revision with an operator token |

```sh
curl -sS -H "Authorization: Bearer $OPERATOR_TOKEN" -H 'Content-Type: application/json' \
  --data '{"question":"shipping"}' http://127.0.0.1:8091/v1/support-east/application/run
```

No publication returns 404. Missing permission or approval returns 403. Quota exhaustion returns 429. Inspect the JSON status for successful, abstained and policy-blocked answers.
