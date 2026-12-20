# AI Trust Centre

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
