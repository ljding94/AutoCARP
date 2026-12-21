# Managed scientific workflows (CA-17)

For one study start with MCP `complete_study`; for a supplied Vm recording use
`analyze_recording`. Both are also available through CLI
`autocarp complete`. Scientific choices stay explicit:

```sh
autocarp complete "$PWD" --study-id cell-pacing --component-id pacing \
  --parameters '{"model":"tenTusscherPanfilov","bcl_ms":500,"duration_ms":2000}' \
  --output completion.json --json
autocarp complete "$PWD" --recording inputs/vm.igb --output completion.json --json
```

Choose one mode. Supplied recordings never launch a simulation. A new study runs,
analyzes, plots and checks replay before exporting its exact index. Longer work
returns same-tool `next_action` arguments for polling. Repeating an unchanged
request checks cached artifacts without restarting science. Changed requests,
modified artifacts and failed requests require inspection and a fresh workspace.
Use the researcher's requested index filename; the default is `completion.json`.
The tool generates no narrative or independent acceptance verdict. Coupled plans
and requested scientific reports can use `complete_workflow` below.

To request named answer and plot files in that same operation, add
`--delivery-options` (MCP: `delivery_options`):

```sh
autocarp complete "$PWD" --study-id cell-pacing --component-id pacing \
  --parameters '{"model":"tenTusscherPanfilov","bcl_ms":500,"duration_ms":2000}' \
  --delivery-options '{"answers":"measurements.json","plot_png":"trace.png","plot_csv":"trace.csv"}' --json
```

The index filename and delivered answer filename are separate. Delivery resolves
the measured references and copies the saved plots; it does not rerun science.
The returned polling action retains these options. Repeating the completed call
checks source and receipt hashes and reuses the delivered files. The same option
works with `--recording` for analysis without simulation. A requested missing
report returns `awaiting_narrative`; follow its report action with your own five
narrative fields, then repeat its `completion_action`.

The completed response lists `checks_performed` and their `validation_scope`.
Independent reference or physiological validation is separate work, rather than
an unfinished artifact-assembly step. Return the requested quantities and links
once complete. The generated index has read-only file permissions to discourage
accidental extension; an owner can bypass permissions, and cached reuse still
checks content hashes. This is an integrity convention, not an OS security boundary.
Additional notes and optional documents belong in separate files.

## Complete an explicit workflow

Use MCP `complete_workflow(workspace, plan, ...)` or CLI
`autocarp complete-workflow /absolute/my-study --plan plan.json --json` for a
whole plan. The plan uses the same schema as `workflow create`: an integer
`schema_version`, a title, and ordered components with explicit study IDs,
parameters and optional saved-state dependencies. MCP advertises these fields
as typed objects. Ask `list_studies` for the supported scientific parameters.

For named files and a report, supply `delivery_options` with the requested
`answers`, `plot_png`, `plot_csv`, `report_directory` and `report_spec` paths.
Multi-component delivery also needs an explicit `primary_component`. Omit the
report paths when no report is requested; omitting delivery entirely returns
all component facts and artifact links without implicitly creating a report
or evidence index.

```sh
autocarp complete-workflow /absolute/my-study --plan plan.json \
  --delivery-options '{"answers":"answer.json","plot_png":"figure.png","plot_csv":"figure.csv","report_directory":"report","report_spec":"report-spec.json","primary_component":"pacing"}' \
  --wait 0 --json
```

While `state` is `running`, repeat the returned same-tool `next_action`
arguments. At `awaiting_narrative`, inspect the actual facts and figures, write
your own `summary`, `methods`, `results`, `limitations` and `conclusions`, add
that five-field `narrative` object to the returned arguments and resume. The CLI
accepts the object as `--narrative-json`. `summary` is a string; the other four
fields are nonempty arrays of paragraph strings, matching the returned template
and typed schema. AutoCARP binds measured claims and
assembles the report; it does not write the interpretation. `completed` means
the explicitly requested files exist and their source bindings were checked.
Reply with the results and links at that point.

The complete plan, delivery request and execution limits remain fixed across
resumes. Polling wait may change. Completed repeats verify the original files,
reports and delivery receipt without rerunning simulations or repairing deleted
outputs. Failed or interrupted work stops for inspection. Within a managed
workspace, lower-level execution cannot add an unregistered original or replay
run beside a coordinator-owned attempt; use the managed operations there.

The agent chooses the scientific protocol and writes its interpretation. The
shared Python core handles paths, frozen parameters, checkpoints, measurements,
figures, original-file integrity and portable report assembly. CLI and MCP call
the same implementation. This adds no autonomous agent or second model.

1. Ask `list_studies` for parameter schemas; choose supported models/protocols.
2. Create an absolute workspace with `manage_workflow(action="create", plan=...)`.
3. Call `advance` once. Its detached worker runs all simulations, then analyses
   and figures, then replays. `poll` supports `since_revision` and a wait up to
   30 seconds so the agent need not build a shell orchestration/polling loop.
4. Read `brief`: compact measured quantities, units, real source paths, warnings,
   resolved inputs and a five-field narrative template. Inspect the figures.
5. Write your own summary/methods/results/limitations/conclusions JSON. `report`
   with `narrative_path` (or a typed inline `narrative` object) supplies the artifact registry and exact claim bindings,
   validates them, and creates a new HTML/PDF version. It generates no prose.

```sh
autocarp workflow create /absolute/my-study --plan plan.json --json
autocarp workflow advance /absolute/my-study --timeout 900 --budget 3600 --json
# Use the returned revision; repeat only while queued/running.
autocarp workflow poll /absolute/my-study --since 0 --wait 30 --json
autocarp workflow brief /absolute/my-study --json
# Agent writes five narrative fields to report-narrative.json.
autocarp workflow report /absolute/my-study --narrative /absolute/my-study/report-narrative.json --json
```

Legacy individual `run`, `analyze`, `replay`, `context` and full `spec_path` report
submission remain supported. Use `field-summary` for compact whole-volume
activation plus actual IGB clocks, or `cell-summary` with BCL for Vm/Cai facts,
when analyzing provided data without a new simulation. Both support fresh output
JSON files for exact source binding.

A background job writes status under `evidence/jobs/` and returns immediately.
Its stdin is detached and diagnostics go to private files. Only one worker owns
the workspace lock. Successful stages are idempotent, failures stop the pipeline,
and no study is silently retried. Scientific code hashes and frozen input/plan
hashes are checked at phase boundaries. The workflow budget stops new phases
when exhausted; individual simulations and plotting subprocesses retain their
own timeouts. An analysis phase already executing may finish after the overall
budget boundary. `poll` reports a vanished worker as interrupted, never success.
A worker on a laptop still needs that laptop awake; run the configured host on
Spark for laptop-independent execution.

Narrative-only submission preserves exact source bytes and uses fresh root-level
`report-spec-NNN.json` files. The agent cannot override protocols, measurements,
artifact paths or bindings through the five narrative fields. Its narrative is
also copied as a source asset. Custom full specs remain available when additional
measurements or figures are needed.

`workflow.json` keeps requested and resolved inputs separate. `original/` contains
first simulation attempts; explicit failed retries use `attempts/`. Measurements
and figures use separate versioned `analysis/` and `figures/` folders. Replays use
`replay/`; reports use `reports/report/vNNN/`. External mesh/state inputs are hash
bound. Saved-state dependencies require an earlier compatible cell model.

Completed simulation trees are hash sealed. AutoCARP refuses new outputs under
those trees and detects changed, added or missing files before later actions.
This is accidental-mutation protection, not an operating-system sandbox against
a malicious shell. `snapshot.json` records the full first-attempt original tree
before the first replay as a flat `{relative_path: sha256}` map, usable by
independent file-audit tools. Previously saved `{schema_version: 1, files: ...}`
snapshots remain readable without rewriting them. Evidence exports select the
correct JSON pointer for either format. Every original file remains covered.
New executions and retries are then frozen. Replay
compares actual numerical recordings, not generated figures or report text.

Successful stages are idempotent. `status` reads checkpoints even while another
action holds the workspace lock. After an interrupted run, `recover` marks the
attempt failed only if its recorded process is gone. A missing identity or live
PID requires inspection; the core never kills it or silently starts another run.
`--retry` preserves failed evidence and uses a fresh attempt. Protocol changes
require a new workspace. Concurrent processes cannot mutate the same workflow.

CV calibration records target, achieved speed and their absolute difference.
A full-precision `tune.json` velocity is checked against the formatted result and
used for tolerance decisions when available. Only an explicitly supplied `acceptance.speed_abs_tolerance_m_per_s` creates a
numerical target gate. A cable calibration does not alter a separate Niederer
slab's conductivity. Spatial movies show actual saved frames and sampled volume
points; gray activation points have not crossed the threshold. Organ studies
remain bounded isotropic research demonstrations with placeholder fibers.

Execution success, source-value binding and numerical replay equality do not
establish physiological validity, convergence or independent reference agreement.
Use separately pinned references and independent raw-data checks for those claims.
The separate CA-16 evidence audit never changes its frozen grades.

## Export a measured evidence index

After analysis, use `workflow export` to publish a machine-readable index of the
actual outputs. It validates existing source files, exact parameter/measurement
JSON pointers and units, the selected primary plot, snapshots and report paths.
It generates no scientific narrative or independent acceptance verdict.

```sh
autocarp workflow export /absolute/study --export-options \
  '{"output":"requested-index.json","primary_component":"slab","require_replay":true,"require_report":true}' --json
```

Use the researcher's requested component labels. `component_aliases` maps existing
workflow IDs to those labels without changing scientific parameters. `measurements`
can select named quantities advertised in `brief`; missing or ambiguous quantities
stop export. The output filename is optional and otherwise versioned. Explicit
outputs never overwrite an earlier index. Multi-component studies require an
explicit primary component; available report paths are included automatically.

For a provided Vm IGB recording, `science recording-bundle` measures and plots the
existing data and creates the same index shape in one call. It does not simulate.
The input must be a path or input symlink inside the workspace; its source bytes
are fingerprinted before and after analysis. This explicit input alias may point
to an external provided file. Derived outputs stay inside the workspace and
outside input/original trees.

```sh
autocarp science recording-bundle /absolute/study/inputs/vm.igb \
  --options '{"workspace":"/absolute/study","output":"requested-index.json"}' --json
```

The index's `status: complete` refers to artifact assembly. Source bindings,
independent numerical checks and physiological validity remain distinct.

## Deliver the requested files

Execution-job completion covers run/analyze/replay. A requested scientific report
still needs an agent-authored narrative. Use `deliver_workflow(workspace,options)`
over MCP, or the shared CLI action below, to publish requested filenames from
actual measured references and existing plot/report bytes.

```sh
autocarp workflow deliver "$PWD" --delivery-options '{"answers":"answer.json","plot_png":"figure.png","plot_csv":"figure.csv","report_directory":"report","report_spec":"report-spec.json","primary_component":"pacing"}' --json
```

Choose the user's paths and actual primary component; omit report paths when no
report is requested. `measurements` optionally selects exact measured names.
Missing reports return `awaiting_narrative` with facts and the next report action;
the core never writes scientific prose. Write the five narrative fields, run
`workflow report --narrative agent-narrative.json`, then repeat delivery.

Completed delivery produces exact typed flat answers, byte-identical copies and
a source-bound receipt. Identical calls reuse verified files; altered sources or
outputs refuse cached success. Existing destinations, symlinks, protected raw
trees and overlapping requested paths are rejected. Partial I/O failure preserves
diagnostics and does not publish a success receipt. The bundle limit is1,000
source entries/32MiB; raw simulations stay in their sealed original directories.
These checks establish delivery integrity, not physiological validity.
