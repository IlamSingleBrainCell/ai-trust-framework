# AI Trust Centre

For measured validation and the dashboard, see the [V1.5 release workflow](centre.md). The earlier control-only review is still supported.

The local control catalogue adapts the inventory's five pillars. Its gate assignments are proposed project settings. The [NIST AI RMF](https://doi.org/10.6028/NIST.AI.100-1) and [Generative AI Profile](https://doi.org/10.6028/NIST.AI.600-1) are reference materials. The starter provides no certification.

| Function | Suggested evidence |
|---|---|
| Govern | Scope, accountable owner, risk tolerance and review authority |
| Map | Assets, data flows, affected people, use cases and risks |
| Measure | Versioned evaluations, sample sizes, error analysis and reviewer findings |
| Manage | Decision, mitigations, incident response and re-evaluation date |

## Reviewing a release

Identify the exact release, including the prompt, model, retrieval index, tools and policy versions. Record results for each control after reviewing its evidence. Each entry needs status `pass`, a reviewer name and a nonempty evidence reference. Use `pending` or `fail` otherwise. Do not place protected evidence in version control. Missing records block their assigned gate.

The command checks completeness and release matching. It cannot inspect linked evidence, establish reviewer independence, validate signatures or measure model quality. A human release authority must verify the evidence and make the final decision. Any failed gate should stop rollout. Reassess after incidents, material updates or drift.

## Suggested evaluation work

Use a reviewed test set with supported and unanswerable questions. Measure unsupported claims, unsafe answers, unintended actions, correct abstentions and task success. Test against relevant user groups. Establish thresholds before scoring. Calibration metrics require representative labelled observations and meaningful probabilities. The extractive demo does not estimate probabilities.

## Version 1 release procedure

1. Pin the code revision, data, model and deployment scope. Run `python -m aitrust modules` to inspect all selected adapters and mapped controls from [trust/modules.json](../trust/modules.json).
2. Run `python -m aitrust evaluate` for the sample regression suite or supply `--dataset path.json` after the subcommand. Each item requires question and expected status. Successful answers require a nonempty contains substring and an expected source ID. Failed row numbers are one-based. Use reviewed examples appropriate to the configured data. Evaluation consumes normal model and request budgets.
3. Copy the evidence template to a protected location. Enter the release ID and the exact fingerprint from the reviewed configuration. Complete the independent assessments. Run `python -m aitrust gate runtime/evidence.json --release v1.0.0`. Apply the same global --config overlay to all three commands.
4. A profile mismatch or incomplete control blocks readiness. The report shows the gates and affected modules. A missing or wrong release ID exits with a configuration error. Treat any nonzero exit as blocking.

The fingerprint covers parsed settings (audit filename only), source bytes, module mapping and control rows. Review the code revision, external provider versions, custom adapter implementation, environment and evidence separately. The low-level assess function only checks the original evidence format. Use review or the CLI for profile checks. Protect the review inputs and release job independently. CI does not approve releases automatically.
