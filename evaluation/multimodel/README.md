# Small development gates before broad comparisons

The default loop is **two fixed tasks × two models × revised plugin only = four
attempts**. Use `cell-475` (a fresh cell simulation and exact evidence export) and
`trace-real-window` (analysis of supplied data with its actual clock). These expose
the current adoption/index-assembly failures without repeating an entire cohort.
Ergo and Gemma 4 31B both run, even when one produces a failed attempt. A model
outage is an infrastructure block, not a switch to a different model.

```sh
python -m evaluation.multimodel.development \
  --root /fresh/four-attempt-gate --spec /private/models-and-candidate.json \
  --source-summary /frozen/ca18-primary/summary.json \
  --core-gate /verified/real-artifact-gate.json
```

The task descriptors, scientific/contract checks and original per-case budgets
stay fixed: 360 seconds for cell and 300 for provided data, at most 120 tool calls.
One complete gate therefore has at most 22 minutes of case budgets, plus setup
and bounded availability checks. Run detached on Spark with a 35-minute outer
limit. Required regressions run before agents. No automatic case retry or manual
assistance occurs within an attempt. Each iteration uses fresh workspaces and an
immutable candidate; retain every failed iteration.

Inspect all four attempts, independent acceptance, observed export/bundle calls,
exact figures/indexes, tokens/cache coverage, tools and time. A helper call alone
does not establish scientific correctness. All four must pass both independent
acceptance and the helper-adoption check before expanding to a small predeclared
breadth check covering restitution, tissue, prepared organ and workflow reporting.
There is **no automatic 108-attempt launch**. Native/earlier-plugin comparisons
belong to a later frozen candidate; these small, repeatedly inspected development
tasks cannot establish comparative efficacy or generalization.

The first 108-attempt CA-19 run was stopped on user direction after 19 completed
Ergo records and one interrupted case. Gemma had not started. Records and failures
are preserved in the [stopped checkpoint](../../control_center/stages/ca-19/interim-results.json).
Its first six revised-plugin attempts read the skill but bypassed the new index
export path; all six were rejected for extra metadata before numerical acceptance.
The skill now puts executable CLI workflow/export and recording-bundle instructions
first. Whether agents follow them must be measured by this small gate.

## Later matched comparison on fixed hard tasks

Before that comparison, advance through breadth **one family pair at a time**:
restitution-575 → slab-dx450 → organ-175 → workflow-cell. Each step runs one
unchanged task on Ergo and Gemma, revised plugin only. These are the first declared
variants in the frozen family ordering, selected before seeing candidate outcomes.
`evaluation.multimodel.breadth` requires the complete passing preceding gate for
the **same candidate**, including both models, scientific checks, input integrity
and observed plugin use. A failed step blocks expansion; a changed candidate must
re-establish its gates. Do not pool the best attempts across different revisions.

```sh
python -m evaluation.multimodel.breadth \
  --family restitution --root /fresh/restitution-pair \
  --spec /private/models-and-candidate.json \
  --source-summary /frozen/ca18-primary/summary.json \
  --core-gate /verified/real-artifact-gate.json \
  --predecessor /complete/four-attempt-gate
```

Per-attempt task/tool limits remain frozen. Two-model case budgets total at most
12/20/30/40 minutes for restitution/tissue/organ/report respectively, plus setup.
Every pair writes checks, figures, source bindings and full resource accounting.
It never starts the next family or a mass comparison automatically.

The CA-19 development experiment uses **Ergo and Gemma 4 31B**, reported
separately. For each model, the native agent, CA-16 plugin (`ccfb4b0`) and revised
plugin receive the same 18 CA-18 hard tasks, raw inputs, prompts, scientific
grader, artifact contract and per-task limits. One attempt per model/task/arm
makes 108 attempts; each model/arm has 18 attempts. At least 15/18 revised-plugin
passes are needed to exceed the 80% target. No winning result is guaranteed.

These tasks have been inspected during product development, so this is not a
held-out generalization test. Each model uses one identical configuration across
all three arms. Ergo keeps its frozen Responses API configuration; Gemma uses its
advertised Chat Completions endpoint and context limit. Cross-model latency/token
differences are not controlled hardware or API-efficiency claims.

The primary `evaluation.reliability.verify`, registry, public contract and task
descriptors stay byte-for-byte frozen. Three-arm order rotates across tasks,
balancing which arm runs first. Attempts and model cohorts are sequential. Inputs,
models/skills, old/revised installed wheels, evaluator source and reference
manifests are fingerprinted. Linux isolation denies hidden graders/references and
other plugin versions. There are no automatic case retries or manual help.

A separate metadata-tolerant sensitivity audit is declared before this experiment:
it ignores extra object keys only, retaining every other scientific, source,
execution and integrity gate. It never replaces the frozen primary verdicts.
This distinguishes a known public-contract ambiguity from a product improvement.

Resource reporting includes all attempts and success-only subsets, median/mean/p90
time and tool calls, Pi input/output/cache counters, assistant-message starts,
usage coverage, and resources including failures per accepted deliverable. Cache
prefixes are repeatedly counted across requests; these are not unique text
lengths. Missing reasoning/unfinished-response usage is not imputed as zero.
Local dollar and GPU-compute cost remain unknown without an actual pricing or
measurement basis. Client-side zero price fields are not invoices.

Run on Spark with a private spec outside Git:

```sh
python -m evaluation.multimodel.campaign \
  --root /fresh/matched-run --spec /private/models-and-variants.json \
  --source-summary /frozen/ca18-primary/summary.json \
  --gate /verified/real-artifact-gate.json
```

The final experiment will enumerate all eligible available local coding models,
with compatibility/availability decisions recorded before measuring outcomes.
Embedding/reranking services cannot execute these coding-agent tasks. Do not
select models or tasks based on favorable outcome rates or silently substitute a
cloud model. No shared inference service needs to be stopped or reconfigured.
