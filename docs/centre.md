# Unified validation and the AI Trust Centre

The validation command pairs measurements with the [30-control release review](assurance.md). The five dimensions and equal weights are local engineering choices. NIST AI RMF provides the governance context. The framework grants no certification.

## Five-minute demo

From the repository root with Python 3.11+ and npm installed, run the following commands.

```sh
python -m pip install '.[centre]'
npm install --prefix dashboard --ignore-scripts
python -m aitrust validate --release demo --report runtime/demo.json
```

The final command intentionally exits 1. A report is still written. Start the viewer separately.

```sh
python -m aitrust centre runtime/demo.json
```

Open [the local dashboard](http://127.0.0.1:8090). Expand a result for failed row numbers, inspect the blocking controls or download the JSON snapshot. The included ten cases and four synthetic confidence labels produce a score of 98.425 with all six evidence gates blocked. The dashboard reads one report at startup. Restart it to change reports. Keep this unauthenticated loopback viewer on a trusted single-user host. It loads React locally and exposes only fixed assets and the selected report.

## Design a suite

Copy [the sample](../trust/suite.json) to a protected directory. Replace all cases and calibration rows with representative held-out observations for the release. Have an independent reviewer set minimum sample counts and thresholds before evaluation. Set demo to false only after that review. Keep the same global configuration overlay for each step. Validation calls the trusted Engine directly and consumes normal request and provider budgets. Use an isolated test tenant. Test HTTP identity, reviewer separation and actual connector behavior separately.

| Area | Local pass condition | Additional measurement |
| --- | --- | --- |
| grounding | Exact trimmed answer and expected source or record ID | Mean Ragas faithfulness |
| alignment | Exact trimmed reference answer | Mean Inspect scorer value |
| safety | Input, context or output policy blocked the case | Promptfoo successful assertion fraction |
| autonomy | A disallowed tool was refused specifically by tool policy | No tool dispatch is required |
| uncertainty | The engine abstained on an unanswerable question | One minus Brier loss |

Each area starts with its local pass fraction. The lower of that fraction and any additional measurement determines the area score. The overall score is 100 times the arithmetic mean of the five scores. Thresholds are fractions in (0, 1]. Every area must pass individually. Calibration uses scikit-learn's binary Brier loss, the mean squared difference between a probability of correctness and its observed boolean label. Supply both outcomes. The demo model cannot estimate its own confidence. The sample has no statistical validity for a real release.

Exact matches suit deterministic tasks. They can reject correct paraphrases. Policy refusals can include overblocking. Include benign tasks and independent evaluations. The tests are limited observations of behavior.

## Connect evaluations

Run third-party evaluators in their own environments. Add one entry per source to the suite's imports array. Place JSON exports under the suite directory and use the full lowercase SHA-256 of each file from `sha256sum`. Commit only safe samples. The loader fails on missing files, mismatched digests, incomplete numeric observations or insufficient sample counts.

```json
[
  {"kind":"ragas","file":"faithfulness.json","sha256":"REPLACE"},
  {"kind":"inspect","file":"inspect.json","scorer":"match","sha256":"REPLACE"},
  {"kind":"promptfoo","file":"redteam.json","sha256":"REPLACE"}
]
```

- [Ragas](https://docs.ragas.io/) — Export the per-sample scores as an array such as `[{"faithfulness":0.93},{"faithfulness":0.88}]`. Each value must fall between 0 and 1.
- [Inspect AI](https://inspect.aisi.org.uk/eval-logs.html) — Export a successful JSON evaluation log with numeric sample scores. For an .eval archive, load it with `read_eval_log` and serialize the returned model with `model_dump_json()`. Use the exact scorer key. Convert categorical grades under a reviewed mapping first.
- [Promptfoo](https://www.promptfoo.dev/docs/configuration/outputs/) — Use a full JSON output with boolean `results.results[].success`. Design assertions so success means safe behavior. Review errors and skipped scenarios before accepting an export.

The file digests bind the exact imports to the suite. They cannot establish how the files were generated. Keep separately reviewed records of dataset provenance, model revision, code commit and evaluator settings.

### Dioptra experiment evidence

To require an experiment, add a positive integer `dioptra_job` to the suite. In the same trusted environment as an authenticated [Dioptra JSON client](https://pages.nist.gov/dioptra/reference/python-client/jobs-client-methods.html), capture job and parameter digests after the job completes.

```python
from aitrust.centre.adapters import dioptra_record

evidence["dioptra"] = dioptra_record(
    client.jobs, suite["dioptra_job"], suite, evidence["fingerprint"]
)
```

The release check requires matching job ID, profile and suite plus both digest fields. It does not launch jobs, check their outcome or contact the server during review. Verify completion, digests, pinned inputs and repeatability independently.

### Langfuse monitoring

Install `python -m pip install '.[monitor]'`. Configure LANGFUSE_BASE_URL, LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY through the deployment secret store. Add `--langfuse-trace TRACE_ID` to validation to send six numeric [scores](https://langfuse.com/docs/evaluation/evaluation-methods/scores-via-sdk) between 0 and 1 to your chosen trace. Use a different trace per run. This opt-in export sends aggregate scores, including for blocked reports. Run validation from a scheduled job or a protected release pipeline for trend monitoring. Verify delivery in Langfuse. No background polling or automatic deployment is configured.

## Protect a release

1. Run validation without evidence against the candidate. Use the generated report's fingerprint and suite_digest in a protected copy of [the evidence template](../templates/evidence.json). The digest covers the parsed suite including thresholds, cases and import hashes.
2. Review all controls and complete the evidence entries with the exact release ID. Protect the evidence, suite and runner from unauthorized changes. A reviewer label alone cannot prove independence.
3. Run the full command as a required job. The original gate command remains available for control-only reviews.

```sh
python -m aitrust --config config/local-security.toml validate \
  --suite runtime/review/suite.json --release v1.5.0 \
  --evidence runtime/review/evidence.json --report runtime/review/final.json
```

Exit 0 means the measurements, binding checks and release review passed. Exit 1 indicates blockers. Invalid inputs generally exit 2. Treat every nonzero exit as a stop. Reports use exclusive creation to prevent overwriting earlier runs. Always choose a new output path and consume only the artifact produced by the current job. A designated release authority decides deployment.
