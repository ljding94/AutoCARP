# Managed scientific workflows (CA-17)

The agent chooses the scientific protocol and writes its interpretation. The
shared Python core handles paths, frozen parameters, checkpoints, measurements,
figures, original-file integrity and portable report assembly. CLI and MCP call
the same implementation. This adds no autonomous agent or second model.

1. Ask `list_studies` for parameter schemas; choose supported models/protocols.
2. Create an absolute workspace with `manage_workflow(action="create", plan=...)`.
3. Run, analyze and replay, optionally selecting one component at a time.
4. Read `context`: it contains actual artifact paths, exact claim bindings and
   blank narrative fields. Inspect measurements and figures, then write
   `report-spec.json` directly in the workspace.
5. Run `report`. It returns actionable preflight issues or a new versioned
   HTML/PDF report; existing reports are preserved.

```sh
autocarp workflow create /absolute/my-study --plan plan.json --json
autocarp workflow run /absolute/my-study --timeout 900 --json
autocarp workflow analyze /absolute/my-study --json
autocarp workflow replay /absolute/my-study --timeout 900 --json
autocarp workflow context /absolute/my-study --json
# Agent writes the scientific narrative in /absolute/my-study/report-spec.json.
autocarp report-check /absolute/my-study/report-spec.json --json
autocarp workflow report /absolute/my-study --json
```

`workflow.json` keeps requested and resolved inputs separate. `original/` contains
first simulation attempts; explicit failed retries use `attempts/`. Measurements
and figures use separate versioned `analysis/` and `figures/` folders. Replays use
`replay/`; reports use `reports/report/vNNN/`. External mesh/state inputs are hash
bound. Saved-state dependencies require an earlier compatible cell model.

Completed simulation trees are hash sealed. AutoCARP refuses new outputs under
those trees and detects changed, added or missing files before later actions.
This is accidental-mutation protection, not an operating-system sandbox against
a malicious shell. `snapshot.json` records the full first-attempt original tree
before the first replay. New executions and retries are then frozen. Replay
compares actual numerical recordings, not generated figures or report text.

Successful stages are idempotent. `status` reads checkpoints even while another
action holds the workspace lock. After an interrupted run, `recover` marks the
attempt failed only if its recorded process is gone. A missing identity or live
PID requires inspection; the core never kills it or silently starts another run.
`--retry` preserves failed evidence and uses a fresh attempt. Protocol changes
require a new workspace. Concurrent processes cannot mutate the same workflow.

CV calibration records target, achieved speed and their absolute difference.
Only an explicitly supplied `acceptance.speed_abs_tolerance_m_per_s` creates a
numerical target gate. A cable calibration does not alter a separate Niederer
slab's conductivity. Spatial movies show actual saved frames and sampled volume
points; gray activation points have not crossed the threshold. Organ studies
remain bounded isotropic research demonstrations with placeholder fibers.

Execution success, source-value binding and numerical replay equality do not
establish physiological validity, convergence or independent reference agreement.
Use separately pinned references and independent raw-data checks for those claims.
The separate CA-16 evidence audit never changes its frozen grades.
