# Matched development on fixed hard tasks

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
