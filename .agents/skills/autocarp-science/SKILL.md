---
name: autocarp-science
description: Complete cardiac simulation tasks with complete_study (or autocarp complete). Explicit study parameters produce simulation, measured facts, plots, replay and exact artifact index. For provided recordings use analyze_recording; analyze only, never simulate. Coupled plans and scientific reports use manage_workflow.
---

# AutoCARP scientific workflow

Choose the path from the user's request. The agent chooses the exact model,
protocol and interpretation; the core assembles measurements and artifacts.
When complete_study returns completed, the science/index step is done. If the
user requested named answer/plot/report files, use deliver_workflow to publish
those exact paths before replying. Otherwise finish with its links and facts.
Finish means send a normal assistant text reply to the user, with no tool call.
Do not use bash, echo or printf to announce "done", prepare a final response or
repeat successful checks. A shell announcement is another tool call, not the
reply. Once the requested artifacts and checks are complete, send the reply.
Its validation_scope states which checks were done; independent reference or
physiological validation is separate work, not an unfinished assembly step.
"Report a metric" means return the requested quantity, not create a PDF. Create a
report document only when explicitly requested. Preserve the read-only generated
index; do not chmod, overwrite or extend it with report/provenance metadata.

## Supplied recording: analyze it and finish

Call `analyze_recording` with flat arguments (no outer params object):

```json
{"workspace":"/absolute/current/workspace","recording_path":"inputs/vm.igb"}
```

Use the actual input alias. This simple tool always publishes the FINAL
completion.json at the task workspace root. `analyze_recording`
measures the existing IGB, plots node 0 and publishes a `recording` component.
Do not simulate the original protocol just because it is described in metadata.
Do not rename `recording` to the name of an upstream experiment, or wrap this
index in a second completion file. For an explicitly requested custom filename
use complete_study(recording_path=...,output=...) instead. When state is
completed, return the artifact links. Keep the index unchanged. Equivalent CLI:

```sh
autocarp complete "$PWD" --recording inputs/vm.igb --output completion.json --json
```

## New single study: request the whole deliverable

Prefer `complete_study`, including for a single cell. Supply the study ID and
scientific parameters from the request; use `list_studies` if you need its schema.
For example (replace scientific values and paths with the user's request):

```json
{"workspace":"/absolute/current/workspace","study_id":"cell-pacing","parameters":{"model":"tenTusscherPanfilov","bcl_ms":500,"duration_ms":2000},"component_id":"pacing","output":"completion.json"}
```

The core runs the pinned simulation, analyzes and plots actual output, checks
replay preservation/equality and exports the index. If state is running, call
`complete_study` again with the returned next_action arguments. This resumes the
same frozen request; it does not create another simulation. If completed, inspect
the measured facts/figures and present the returned links. Do not hand-write the
index, recreate parsers or add unrelated report/replay metadata to it. Equivalent:

```sh
autocarp complete "$PWD" --study-id cell-pacing --component-id pacing \
  --parameters '{"model":"tenTusscherPanfilov","bcl_ms":500,"duration_ms":2000}' \
  --output completion.json --json
```

Use the requested workspace root when original/ paths are specified there.
Existing outputs and failed attempts are preserved. Unsupported requests stop;
no nearby study/model is substituted. The low-level `study`/`run_study` tools
execute simulations only, so prefer complete_study for an end-to-end task.

## Coupled plans and requested scientific reports

For an explicitly requested report or multiple linked components, use the managed
path. First write plan.json with schema_version=1, title and components; each
component has id, study_id and the exact user-requested parameters. A state
handoff uses initial_state_from naming an earlier same-model cell. Do not run
another copy of a component or copy raw files into original/.

```sh
autocarp workflow create "$PWD" --plan plan.json --json
autocarp workflow advance "$PWD" --json
autocarp workflow poll "$PWD" --wait 30 --json
```

Continue bounded polls if running. A completed JOB means simulation, analysis
and replay finished; it does not mean a requested report has been written.
Then call deliver_workflow with the user's requested output names. For example,
when the user asks for flat answers, a trace and report at these paths:

```json
{"workspace":"/absolute/current/workspace","options":{"answers":"answer.json","plot_png":"figure.png","plot_csv":"figure.csv","report_directory":"report","report_spec":"report-spec.json","primary_component":"pacing"}}
```

Select the actual primary component and requested measured names; omit report
paths when no report document was requested. Equivalent CLI is
`autocarp workflow deliver "$PWD" --delivery-options 'JSON_OPTIONS' --json`.
This reads exact measured values and copies existing plots/report bytes; never
recalculate APD, hand-copy rounded quantities, rebuild indexes or relocate raw
outputs to satisfy filenames.

If state is awaiting_narrative, inspect the returned measured facts, write your
own JSON with exactly summary, methods, results, limitations and conclusions,
and run the returned report action (CLI below). Then repeat delivery with the
same options. Stop only when delivery returns completed and requested files
exist. Repeated identical completed calls check hashes and reuse the files.

```sh
autocarp workflow report "$PWD" --narrative agent-narrative.json --json
```

For prepared organ execution without a supplied compatible paced state, create
a managed plan with an earlier same-model cell and an organ component using
initial_state_from. Keep both requested component names and exact parameters;
a single uninitialized organ run does not perform the state-preparation task.

The core supplies source registries, units and exact claim bindings. You supply
the scientific interpretation. Prepared organ studies require the actual CARP
mesh prefix, explicit um units and DrouhardRoberge. See the managed workflow guide
and scientific reference for parameter/plan schemas.

## Scientific rules

- `conduction-velocity` measures without tuning by default. For a requested
  calibration explicitly set `converge=1`; set an explicit
  `acceptance.speed_abs_tolerance_m_per_s` when a tolerance is requested.
  Keep target and achieved speed separate. `results.dat` is formatted; use
  full-precision tuning evidence when available for a tolerance decision.
- A cable calibration does not set conductivities in a separate Niederer slab.
- A .pts file has no unit metadata: use the input's stated coordinate unit.
  IGB times come from org_t/inc_t, not dim_t, timedt or the requested endpoint.
- APD90 uses complete pacing windows, maximum-dV/dt midpoint, a >40 mV Vm
  excursion and the interpolated 90% repolarization crossing. Subthreshold or
  incomplete responses yield null, never zero. Peak similarity is not proof
  of full-state convergence. Calcium units for supported bench models are uM.
- Activation is the first interpolated upward threshold crossing over the
  whole field. Unactivated nodes stay unactivated, never zero-time. A partial
  window and a sampled visualization do not establish full-heart activation.
- Restitution pairs APD(n) with preceding DI(n-1), pinned column 6. No captured
  S2 response means no measured DI/APD curve; do not invent points.
- Movies show actual saved frames and sampled volume nodes, not an anatomical
  surface. Disclose playback speed, isotropic conductivities, placeholder fibers
  and other simplifications. Exact replay establishes repeatability only.
- Originals are sealed and snapshotted automatically. Put derived outputs
  outside them. Seals detect accidental edits; they are not an OS sandbox.
- Execution, source binding, independent numerical acceptance and physiological
  validity are separate. State what was actually checked. Never publish raw
  simulator logs/buildinfo; keep private logs and minimal extracted evidence.

## Analyze provided data or customize a workflow

Do not run a new simulation when only analysis is requested. Prefer a single
`analyze_output(operation="recording-bundle", path=WORKSPACE_INPUT_ALIAS,
options={"workspace":ABSOLUTE_WORKSPACE,"output":"requested-index.json"})`.
It measures whole-volume activation and the true IGB clock, plots node0 Vm,
and exports a canonical `recording` component with exact references and units.
A provided-input symlink is supported; source bytes are preserved. It writes
versioned analysis bundles and never launches a simulator. Use node only when
a different trace node is requested. This is source-bound analysis, not a
physiological validation claim.

For measurements without a bundle, use
`analyze_output(operation="field-summary",path=IGB,options={"output":FRESH_JSON})`
for whole-volume activation plus the real IGB clock, or `cell-summary` with
`bcl_ms` for complete-window Vm/Cai facts. Both produce compact source-bound
results. Use `plot` for actual trace PNG/PDF/CSV/sidecars, and `plot-activation`
or `animate` with explicit geometry/units for spatial results.

Manual single-study execution, individual managed stages, the full scientific
operation table, definitions and custom full report schema are documented in
[the scientific reference](references/science-reference.md). Use these when
needed; the managed path handles routine study bookkeeping.
