# CA-19 bounded trace/reflection driver

`evaluation.multimodel.iteration` runs a small, explicit development loop on the
immutable original CA-16 archive. It borrows trace reflection and preservation of
multiple candidates from GEPA; it does **not** implement or claim full GEPA.
There is no optimizer inference, patch executor, automatic selection or mass-run
queue. Humans review a hypothesis and freeze a committed plugin before each
registration. Builder text and patches are untrusted proposals.

The exact original summary SHA, historical 36/54 versus 17/54 scores, thirteen
grader/preparation files, task objects, prompts, source data, model settings and
per-task budgets are sealed. `original.py` and scientific scoring are unchanged.
Only plugin skills, tool guidance and shared-core implementation may change.
The evaluator checkout stays clean and committed throughout a campaign; product
candidates use separate immutable installations. Each candidate declares
`source_checkout`, or its `skill_source` must be the checkout's `.agents`
directory. Registration verifies clean HEAD and committed source/wheel/installed
runtime agreement. Required regressions use that candidate's source, tests,
Python command and `src` import path. An evaluator change requires a
separate campaign, preserving the earlier campaign and all its costs.

## Fixed panels and boundaries

| Model | Diagnostic tasks in order | Required sentinel |
| --- | --- | --- |
| Ergo | slab-dt10, organ-150, replay-cell-700, workflow-cell | workflow-cell |
| Gemma 4 31B (`gemma31b`) | organ-150, replay-cell-700, workflow-cell, slab-dt10 | slab-dt10 |

Each model has three previously failing families plus one sentinel. Eight fresh
attempts run for each registered candidate, including failures. At least seven
must pass the unchanged primary grader, both sentinels must pass, and every
attempt must have intact inputs, valid completion and successful cleanup before
the manager can explicitly request confirmation. Scientific acceptance and
observed plugin use remain distinct observations in the retained records.

One chosen candidate can run these reserved **known benchmark variants** on both
models: cell-550, restitution-650, slab-dx400, organ-250, trace-real-window,
workflow-tissue. They cover six families and are disjoint from the diagnostic
panel. `trace-real-window` tests supplied-recording analysis; it is not a matched
alternative replay task. These tasks have historical benchmark outcomes and are
not unseen or held out. No original historical baseline becomes a prospective
Gemma comparison, and no causal or broad efficacy claim follows from this loop.

The append-only pool holds at most three committed candidates. A new candidate
can be registered only after the prior eight-attempt diagnostic has closed and
its reflection has been reviewed. Registration seals the spec, wheel, Python
command, skill bytes, and real core/original-delivery gate receipts. Once
confirmation starts the pool closes. At most 36 actor attempts are possible.

The six-hour ceiling starts at the first `run` and includes setup, required tests,
pauses, reflection and helper inference between runs. Candidate preparation
before that point is separately costed in reflection receipts. Source/preflight
reads are outside an actor attempt and do not change its frozen time/tool limits.
The driver admits a task only if its full original time limit plus 180 seconds
for setup/availability remain. A worker process-group timeout enforces the outer
deadline. TERM/HUP signals unwind through cleanup. Detached actor/workflow
sessions receive Linux same-UID, case-CWD and PID-birth-checked cleanup; no shared
service is signaled. Required-suite temporary directories are scoped for cleanup.
Cleanup receipts are retained and failed cleanup blocks progression. Pausing
does not replenish time. Three full diagnostic candidates plus
confirmation can exceed the ceiling; the honest result is an incomplete campaign,
not shortened task budgets or a reset clock. Required tests have a 600-second
limit and run once per candidate before actors.

## Run on Spark

Use the same private spec shape as `evaluation.multimodel.original`: `common`,
two `model_profiles` and `variants.revised_plugin`. Keep all specs, model configs,
credentials, raw traces and hidden reference data outside Git. Both profiles and
the common environment must remain identical between candidate specs. The
original CA-16 summary must retain its exact bytes and resolvable reference/input
paths. The evaluator environment needs the same scientific/report dependencies
as the existing original runner. No cloud fallback or model-service changes are
performed.

```sh
python -m evaluation.multimodel.iteration init \
  --root /runs/ca19-bounded-loop --spec /private/candidate01.json \
  --source-summary /frozen/ca16-primary/summary.json

python -m evaluation.multimodel.iteration register \
  --root /runs/ca19-bounded-loop --spec /private/candidate01.json \
  --core-gate /verified/candidate01-core.json \
  --delivery-gate /verified/candidate01-original-delivery.json
```

Both gate receipts must contain `passed: true`, `candidate_commit` and
`wheel_sha256` for this exact installed candidate. Before any actor starts, the
manager must wait for **all** builder/reviewer helper inference to end and write
a release receipt. This is an assertion by the manager, not a service-discovery
check by the driver:

```json
{
  "helper_inference_finished": true,
  "candidate_frozen": true,
  "candidate_commit": "FULL_COMMITTED_CANDIDATE_SHA"
}
```

```sh
python -m evaluation.multimodel.iteration run \
  --root /runs/ca19-bounded-loop --candidate 01 --phase diagnostic \
  --release /private/candidate01-release.json

python -m evaluation.multimodel.iteration status --root /runs/ca19-bounded-loop
```

The driver never changes the shared inference server. Run it in a detached Spark
session; laptop disconnection must not own its lifetime. `status` prints aggregate
resources only, grouped by candidate/phase/model. Raw worker logs are retained
and must not be printed: upstream build output may contain private CI URLs.

## Reflect, revise, freeze

Only inspect closed actor traces. A builder may receive sanitized observed
tool/CLI behavior, missing-path/error categories and public task instructions.
Do not provide hidden expected quantities, grader sources, expected.json, other
cases' artifacts, reference answers or a patch containing answer-specific values.
Never send a builder message or manual hint into a live actor attempt. Reflection
may recommend a general plugin correction; a manager reviews and implements it
in the product checkout, runs real artifact gates, and freezes a new installation.

Record a JSON reflection with this shape, including **all** helper attempts,
failed/interrupted builder calls and review calls. Use null for unreported
measurements, never zero by assumption. Empty `builder_resources` is valid only
when no helper inference was used. Evidence hashes point to retained private
receipts; source paths may be recorded in the prose without copying their data.

```json
{
  "manager_reviewed": true,
  "no_hidden_answers": true,
  "automatic_patch_application": false,
  "hypothesis": "A general plugin behavior explains the observed failure category.",
  "trace_evidence": "Closed actor case paths and event hashes; no hidden answers.",
  "proposed_scope": "Exact generic skill/tool/core paths reviewed by the manager.",
  "cost_accounting": "All builder/reviewer calls are listed, including failures.",
  "builder_resources": [{
    "model": "ergo",
    "duration_s": null,
    "tool_calls": 0,
    "usage": {"input": null, "output": null, "cacheRead": null, "cacheWrite": null},
    "usage_coverage": {"complete": false},
    "evidence_sha256": "HASH_OF_RETAINED_HELPER_RECEIPT"
  }]
}
```

```sh
python -m evaluation.multimodel.iteration reflect \
  --root /runs/ca19-bounded-loop --candidate 01 --reflection /private/reflection01.json
```

Then register candidate 02 with a new spec and exact gates, or explicitly run
`--phase confirmation` for the reviewed qualifying candidate. Comparing per-model
acceptance, sentinel outcomes, observed adoption and resource use preserves
tradeoffs across candidates; the driver does not pool the best cases or pick a
winner automatically. The reserved panel has no automatic successor.

## Stop, resume and interruptions

```sh
python -m evaluation.multimodel.iteration stop --root /runs/ca19-bounded-loop
python -m evaluation.multimodel.iteration resume --root /runs/ca19-bounded-loop
```

`stop` lets the current case finish, then blocks further attempts. `resume`
archives the stop request without extending the deadline; call `run` again with
the same candidate/phase and a valid manager release. An exclusive campaign lock
prevents simultaneous driver processes. Completed scientific failures are skipped
on resume exactly like successes; no extra attempt is purchased by a restart.

A hard interruption preserves the case directory and closes its slot as an
interrupted/infrastructure record on resume. Available event usage, tool calls and
coverage are recovered; an unmeasured full duration is null and an observed file
activity span is retained separately. A saved completed primary verdict is never
rewritten, while interruption/input/cleanup observations can block progression.
No retry occurs. Independent cleanup evidence is required before the next slot:

```json
{
  "passed": true,
  "case_processes_alive_at_agent_exit": false,
  "attempt_path": "/runs/ca19-bounded-loop/candidates/01/diagnostic/ergo/slab-dt10",
  "evidence": "Retained independent process/ownership cleanup receipt path and hash"
}
```

```sh
python -m evaluation.multimodel.iteration resolve-cleanup \
  --root /runs/ca19-bounded-loop --candidate 01 --phase diagnostic \
  --model ergo --task slab-dt10 --receipt /private/cleanup-review.json
```

This records a cleanup resolution and leaves the failure, missing usage and
original verdict intact. Orchestration resource reports exclude interrupted or
integrity-blocked cases from success-only totals even when an earlier partial
summary contained a passing primary verdict. That primary verdict remains saved.
An interrupted/failed regression suite is also retained
and blocks that candidate; it is not rerun automatically.

Every actor retains the original cohort protocol, input/source/runtime seals,
events, figures, reports, timing, tool calls, verdict and final response. Aggregate
reports show full-cohort, success-only and failure-inclusive cost per accepted
deliverable, with input/output/cache counters and incomplete usage coverage.
Builder/reviewer resource receipts are exposed separately and must accompany any
overall development-cost claim. Actual monetary/GPU cost remains unknown.

## Local driver demonstration and verification

```sh
uv run --locked python -m unittest tests.test_multimodel_iteration -v
uv run --locked python -m unittest discover -s tests -v
python -m evaluation.multimodel.iteration --help
```

The focused tests execute a synthetic eight-slot driver campaign, resume it,
verify that no slot is retried and check separate Ergo/Gemma full/success-only
resource sums. They also cover frozen subset identity, sentinel admission,
candidate/plan mutation, confirmation choice, release guards, stop/deadline and
interruption recovery. Synthetic test outcomes are not agent or simulation
success evidence. Real Spark evaluation remains manager-released work.
