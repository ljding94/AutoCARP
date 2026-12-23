# Local evaluation models

Use **Mistral 5 Flash** for new large-model tests and benchmarks. The development, breadth, original and campaign runners take profiles keyed `mistral5flash` and `gemma31b`, with exact IDs `mistral-5-flash` and `gemma-4-31b-it-nvfp4`. The full fleet runner expects `mistral-local/mistral-5-flash` and writes to a separate Mistral directory. Keep the same model on both arms.

Before scoring, verify Pi tool use, run the four-attempt gate, and check the scientific and helper-use results. Never relabel prior model evidence. Frozen Ergo experiments and the GPT-OSS campaign retain their original scripts and plans. For the GPT-OSS runner use revision `3d2f170`. Historical continuation scripts are specific to their original models.

See the [model catalog](../../control_center/stages/ca-19/models/catalog.json) and [control center](../../control_center/stages/ca-19/models/index.html). The lab replaced Ergo with `mistral-5-flash` and added `glimmer-1.5-30b`. Keep endpoint addresses in private profiles. Check the exact ID against the local model listing before each new campaign. Historical Ergo configurations require a separately scheduled Ergo service. Mistral passed the Pi read check and completed the [matched study](../../control_center/stages/ca-19/fleet-full/results/index.html). Glimmer remains untested.

# Bounded original-task iteration

The user accepted frozen C3 at 6/8 after the strict development gate failed.
The [separate accepted-comparison pilot](ACCEPTED_COMPARISON.md) measures native
and revised arms on both models without rewriting that gate or its old clock.

The [final-candidate continuation](CONTINUATION.md) can verify completed
qualification, run the final eight cases, and conditionally launch a separately
frozen 24-attempt native/revised comparison. It needs an exact manager-reviewed
policy; all phases share the original six-hour clock. It never changes the
plugin or chooses another candidate automatically.

The [CA-19 trace/reflection driver](ITERATION.md) adds an explicit eight-attempt
diagnostic panel, at most three immutable candidates, one reserved known-variant
confirmation panel and a six-hour ceiling. It preserves the original runner and
graders. Manager release after helper inference ends is required before actors;
there is no automatic patch application, case retry or mass-run expansion.

# Requested broader original-task diagnostic

The user requested a larger test set after the failed four-attempt diagnostics.
For this revision, use `--coverage breadth --delivery-gate VERIFIED_JSON` with
`evaluation.multimodel.original`: six predeclared first variants × Mistral/Gemma =12
attempts. The tasks are cell-450,restitution-550,slab-dt10,organ-150,
replay-cell-700 and workflow-cell. This is a user-requested diagnostic expansion,
not a claim that the previous four-case agent gate passed.

The new candidate must first pass the required suite and real original replay/
report delivery checks. All original prompts, scientific graders, inputs and
300/300/480/900/300/900-second limits remain unchanged. Every failure and resource
counter stays in the result. Total case budgets are106minutes; run detached with
a150-minute outer deadline. No automatic retry or subsequent mass comparison.
The unchanged historical36/54 vs17/54 baseline and two earlier small original
probes remain separate. A fresh native comparison and held-out evaluation remain
future work;12known-task attempts cannot establish broad efficacy.

# Original-dataset development (current direction)

On user direction, development returns to the original CA-16 benchmark:36/54
AutoCARP versus17/54 native Pi, both using Ergo. Preserve that exact108-case
archive and its original grading contract; do not pool it with CA-18 or call a
dataset change a plugin improvement.

The first fixed pair is replay-cell-700 and workflow-cell on Mistral and Gemma4 31B,
one fresh attempt per task/model, revised plugin only:four attempts. It checks
replay preservation and scientific-report orchestration before expanding. This
is a known-task development probe, not a new native comparison or multiscale
efficacy estimate. The current product candidate is measured unchanged first.

```sh
python -m evaluation.multimodel.original \
  --root /fresh/original-development --spec /private/models-and-candidate.json \
  --source-summary /frozen/ca16-primary/summary.json \
  --core-gate /verified/real-artifact-gate.json
```

The runner verifies exact original primary-summary bytes and original scientific
grader/public-preparation dependencies against recorded evaluator6cee0601. The
original answer.json request, prompts, schemas, inputs and300s/900s budgets stay
unchanged; no newer completion contract is injected.120tools and the original
repeated-call limit remain. Four case budgets total40minutes; use a55-minute
detached Spark deadline, including setup and required regressions. No retries,
manual case help or automatic expansion.

Cleanup is recorded separately for safety and blocks further execution if it
fails; it is not retroactively added to the original scientific grading rule.
Retain all failures, token/cache coverage, tools, time and actual figures/reports.
Historical Ergo controls cannot establish a Gemma gain. Before claiming a new
effect, freeze the plugin and run matched native/earlier/revised arms on the same
original tasks and model settings. Current APIs/hosting versions and known
original discovery limitations remain documented.

# Archived harder-task development gates

The previous harder-task loop is **two fixed tasks × two models × revised plugin only = four
attempts**. Use `cell-475` (a fresh cell simulation and exact evidence export) and
`trace-real-window` (analysis of supplied data with its actual clock). These expose
the current adoption/index-assembly failures without repeating an entire cohort.
Mistral and Gemma 4 31B both run, even when one produces a failed attempt. A model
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
unchanged task on Mistral and Gemma, revised plugin only. These are the first declared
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

The CA-19 development experiment uses **Mistral 5 Flash and Gemma 4 31B**, reported
separately. For each model, the native agent, CA-16 plugin (`ccfb4b0`) and revised
plugin receive the same 18 CA-18 hard tasks, raw inputs, prompts, scientific
grader, artifact contract and per-task limits. One attempt per model/task/arm
makes 108 attempts; each model/arm has 18 attempts. At least 15/18 revised-plugin
passes are needed to exceed the 80% target. No winning result is guaranteed.

These tasks have been inspected during product development, so this is not a
held-out generalization test. Each model uses one identical configuration across
all three arms. Use local Chat Completions profiles for Mistral and Gemma with each model’s advertised context limit. Cross-model latency/token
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
