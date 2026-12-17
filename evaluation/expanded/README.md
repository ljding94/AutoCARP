# CA-16 expanded paired evaluation

18 tasks in six related families × native/AutoCARP × three repetitions = 108
primary attempts. Pi and the configured private/local Ergo endpoint run on Spark.
No cloud fallback or laptop proxy. This is a new cohort; CA-12 is unchanged.

`design.py` fixes all scientific descriptors before the pilot. `catalog.py`
produces identical arm-neutral requests and a common reporting contract. Both
arms receive upstream sources, raw inputs, scientific Python including ReportLab,
and equal per-task budgets. Treatment additionally receives the frozen installed
AutoCARP wheel and skills/MCP/CLI. Plugin adoption is diagnostic, not a primary
success requirement. Native runtime access is explicitly denied and probed.

`prepare.py` invokes pinned upstream entry points directly. `verify.py` never
imports AutoCARP science. It checks finite answers, raw complete bench/IGB arrays,
real clocks, source-bound CSVs, original preservation before replay, state load
and every initial node. Workflow PDFs use a common generic schema: no
AutoCARP-specific renderer, manifest fields or provenance are required of native.
Native generic reports and deliberately wrong claims are tested separately.

Figure CSVs and GIF frame counts/variation are checked automatically. Figure
pixels, narrative interpretation and PDF layout still require human review;
automated reports carry a preliminary cover. No convergence, complete-heart
activation, fresh installation, broader-host or physiological claim is implied.
Six families, parameter variants and repeated trials are correlated: report
family-level and descriptive matched results, not 108 independent problems.

## Unattended phases

1. Verify source/wheel identity, scientific environment and required tests.
2. Independently prepare six differently parameterized pilot references.
3. Run 12 separate unscored pilot attempts, one pair per family.
4. Gate on instrumentation/isolation/timing/integrity, never favorable agent
   pass rates. Pilot scientific failures remain failures and do not select tasks.
5. Prepare independent references and freeze the 18 main tasks and answer keys.
6. Run 108 sequential paired attempts, alternating first arm by task/trial.
7. Generate saved-source inspection for every run, GIFs for recorded spatial
   fields, retained agent workflow PDFs and a preliminary comparison PDF.
8. Run nine AutoCARP-only scope/error controls, excluded from primary rates.

A fresh output root is mandatory. Checkpoints retain every attempt and all
failures without automatic retry. The endpoint is checked before each attempt;
unavailability pauses only between attempts, within a six-hour total allowance.
Each attempt also has the same 120-tool/eight-identical-stalled-call limit in
both arms, with no early stopping merely because an answer file appeared.
An in-flight failure is never restarted. Invalid timing, source/runtime/input
changes or evaluator/integrity failures block the campaign and preserve evidence.
The detached outer worker has a 33-hour deadline, including bounded pauses.
Scientific timeouts vary by task from 240 to 1500 seconds, equally in both arms;
the primary deadline sum is 17.3 hours, not an expected runtime prediction.

```sh
# Run from a clean, committed checkout on Spark, using a separately installed
# candidate and the same private Ergo endpoint as the previous demonstrations.
python -m evaluation.remote.job start \
  --root /absolute/runs/ca16-campaign-job.1 --name ca16-campaign-1 \
  --cwd /absolute/frozen-checkout --timeout 118800 -- \
  /absolute/scientific-python -m evaluation.expanded.campaign \
  --root /absolute/runs/ca16-campaign.1 \
  --spec /absolute/private/ca16-spec.json --mesh /absolute/prepared/heart
```

`public/progress.json` contains phase/completion/heartbeat information, without
scientific answer keys. Reports become available under `public/pilot/` and
`public/comparison/` only after their cohorts finish; raw logs/events never enter
publication. A separate loopback-only HTTP viewer may serve `public/`; SSH
forwarding is needed only to view that page, never to run the campaign.
Read `completion.json`, `failure.json`, `pilot-gate.json` and each case's
`verification.json` on return. Completion is `complete_awaiting_human_review`.
Do not describe a blocked, incomplete or automatically rendered run as final.

## Recover publication after a completed cohort

If all 108 primary records and their integrity check exist, `finalize` can repair
publication and execute only controls that were never started. It refuses a
changed candidate or changed frozen scoring source, fingerprints the full primary
archive before and after, and never reruns or regrades primary agents:

```sh
python -m evaluation.expanded.finalize --campaign /absolute/existing-campaign \
  --spec /absolute/private/spec.json --output /absolute/fresh-finalization
```

The original failure, partial publication and frozen archive remain intact.
Bracketed citation hosts are copied without DNS/IP parsing. Credential-bearing
unbound diagnostic text gets an explicit public stub with its private source hash;
source-bound scientific artifacts still fail closed. Referenced local PNG/GIF
images in agent-written HTML are copied only from inside its workspace. Recovery
completion is recorded in the new finalization root and the public progress file.
