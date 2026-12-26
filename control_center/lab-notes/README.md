# AutoCARP lab notebook

Open [the notebook](index.html) locally or from the [control center](http://127.0.0.1:8765/lab-notes/). This folder is the research record for the paper. Stage folders remain the source of experimental evidence.

| File | Unit of observation |
|---|---|
| [Paper evidence index](evidence.md) | Reporting scope, source revisions, exclusions and open questions for each study |
| [Study history](history.csv) | One prior experiment or related series, including exclusions and links relative to control_center |
| [Tier 1 comparisons](tier1-pairs.csv) | One matched model, task and trial. A 1 denotes acceptance under the frozen grader and a 0 denotes failure. |
| [Tier 1 resources](tier1-arms.csv) | One model and arm. Minutes and calls include failures. Token counts include only complete cases. |
| [CA-20 public smoke](ca20-smoke.csv) | One unscored attempt per model, task and arm. Includes failures, adoption, usage coverage and separate MCP event and call counts. |
| [CA-20 integrity controls](ca20-controls.csv) | One unscored attempt per model, control and arm. Includes failed checks, requests, recorded model messages and usage coverage. |
| [Source manifest](sources.json) | SHA-256 of each indexed source file, with paths relative to control_center |
| [Frozen comparison](../stages/ca-19/tier1/comparison.json) | Published arm summaries, trial outcomes and source summary digests. Only the five completed cohorts enter the tables. |

## Dated decisions

- **2026-12-24** · The shared Nemotron run stopped after 35 attempts. Keep it and the four pilot runs outside the five-model comparison. Use a fresh dedicated Spark cohort.
- **2026-12-25** · The owner approved the separate Tier 2 and Tier 3 protocol. The prior failed development gate remains 3/4. Keep the frozen plugin and separate denominators.
- **2026-12-26** · The last dedicated trial completed. Four audited segments preserved all 108 unique attempts. Store the [published comparison at 129fa79](https://github.com/ljding94/AutoCARP/blob/129fa79/control_center/stages/ca-19/tier1/comparison.json) as the Tier 1 baseline. The descriptive benefit varies substantially by model.
- **2026-12-26** · Independent [reference checks](../stages/ca-20/spark-parity.json) passed on all 12 new tasks under the original tolerances. Some raw arrays differed between hosts. Keep the Spark references pinned. Namespace restrictions blocked live evaluation. Record unrun tasks as pending.
- **2026-12-26, 11:02 EST** · Spark again denied sandbox setup. Before scoring, the owner authorized a MacBook fallback for Tier 2 and Tier 3. The [host decision](evidence.md#planned-host-change) leaves the design unchanged. macOS preflight is pending.
- **2026-12-26, 11:05 EST** · Independent [Mac reference review](evidence.md#mac-reference-review) passed. All 17 expected records matched the published references exactly. Execution preflight remains separate. Neither tier has scored attempts.
- **2026-12-26, 11:29 EST** · The smoke supervisor launched after independent [Mac preflight review](evidence.md#mac-preflight-and-smoke-launch) and the manager’s configuration freeze. Only smoke testing began. Controls and both scored tiers remained pending.
- **2026-12-26** · [Public smoke completed](evidence.md#public-smoke-results) after continuation at 12:39 EST without retries. Of 20 attempts, eight passed, nine timed out and three had other mismatches. Retain all models and tasks. The control plan is frozen pending independent review. Neither scientific tier has started.
- **2026-12-26** · [Integrity controls completed](evidence.md#integrity-controls). Native Pi passed 12/15 and Pi with AutoCARP passed 11/15. All 30 receipts were verified. Keep these results separate from smoke and scientific outcomes. At control completion the scored plan awaited independent review.
- **2026-12-26, 14:07 EST** · The [scored supervisor launched](evidence.md#scored-supervisor-launch) with 120 planned attempts per tier. No scored outcomes are reported here.

## Research handoff

The manager sends the manuscript writer each experiment result and summary, including negative results, interruptions and corrections. Include the source revision, evidence links, denominators, exclusions, verification status and limitations. Label preliminary observations until independent review is complete. The writer organizes the notebook and maintains the evidence for the future manuscript. The manager coordinates experiments, integration and tracker updates. Keep private logs and access details out of manuscript materials.

## Recording the next experiment

1. Before launch record date, question, tier, model and host, plugin and evaluator revisions, task and input hashes, budgets, planned arms, order, repetitions, controls and exclusions. Link the approved plan.
2. After execution record attempted and accepted counts, paired outcomes, timeouts, elapsed time, tools, helper use and token coverage. Preserve stopped attempts, failures and any changes to the plan. Include links to figures, source summaries and independent checks. Keep credentials, private transcripts and machine-specific configurations out of Git.
3. Update the [paper evidence index](evidence.md) with the dated source revision, verification status and remaining gaps. Append the dated interpretation, limitations and next decision here. Add historical records to `history.json` with a public evidence path. For new scored tiers use distinct source tables and exports. Keep Tier 1 frozen. Update `template.html` and the roadmap alongside the evidence. If a result is corrected, keep the previous revision and explain the change.
4. From the repository root run `python3 control_center/lab-notes/build.py` and then `python3 control_center/lab-notes/build.py --check`. Review the source manifest diff and commit the generated files alongside the evidence. The builder uses only local files and never launches an agent.
