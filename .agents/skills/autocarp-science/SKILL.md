---
name: autocarp-science
description: Run, replay, analyze or report openCARP cell pacing, APD restitution, conduction velocity, Niederer tissue/slab and prepared organ studies. Use for single studies, multiple components, saved-state preparation/handoff, exact measured answers and plots, scientific PDF reports, and analysis of supplied Vm/IGB recordings. Route through AutoCARP's shared scientific tools before writing simulation or analysis scripts.
---

# AutoCARP scientific workflow

Read the request's models, protocols, component names and requested files before
executing anything. Choose one route for the whole request:

| Request | Start here |
| --- | --- |
| Analyze a supplied Vm/IGB recording only | `analyze_recording(workspace, recording_path)`; no simulation |
| One new cell, restitution, CV, slab or organ study | `complete_study` with explicit scientific parameters |
| Multiple components, a paced-state handoff, or a requested report document | `complete_workflow` with **all** components before execution |

Use `list_studies` for supported parameter names, defaults and restrictions.
Keep the user's exact scientific choices; unsupported requests stop without a
substitute. The separate `autocarp-researcher` skill covers only the pinned
`cell-to-tissue` initialization comparison.

## Paths and requested files

- `workspace` is the absolute root of the whole task, normally the current
  working directory. Use it consistently for every call.
- `component_id` (or a managed plan component's `id`) names the study and its
  `original/<id>/` directory. Preserve names explicitly requested by the user.
- `output` in `complete_study` is a **JSON artifact-index filename**, such as
  `completion.json`. It is not a component name, raw-output directory, or the
  flat measured-answer file. Keep it outside `original/`.
- For named answers and plots in a single study, include `delivery_options` in
  `complete_study` so it publishes those paths before returning completed. Use
  `complete_workflow` for whole managed plans, or `deliver_workflow` for additional
  delivery after science completes. It writes exact measured values and copies existing plot/report
  bytes to the requested paths. Keep its `options` an ordinary key-value object.

Generated indexes and originals stay unchanged. Do not relocate raw output,
hand-copy rounded numbers, rewrite indexes, or recreate APD/IGB parsers. The
core records source bindings, snapshots originals before replay, and checks
preservation. It does not choose your protocol or write your interpretation.

## One new study

Use `complete_study`, including for restitution, CV and slab studies. Replace
this example's model, parameters and component name with the user's request:

```json
{"workspace":"/absolute/task","study_id":"cell-pacing","parameters":{"model":"tenTusscherPanfilov","bcl_ms":500,"duration_ms":2000},"component_id":"pacing","output":"completion.json","delivery_options":{"answers":"answer.json","plot_png":"figure.png","plot_csv":"figure.csv"}}
```

If `state` is `running`, call the returned `next_action` with the same frozen
request. When `completed`, inspect the measured facts and figures. Simulation,
analysis and replay are assembled, and any supplied `delivery_options` have
finished. If a requested report is missing, `awaiting_narrative` returns its
report action and a `completion_action` to resume after you write your interpretation.
Do not start a second `complete_study` component in this workspace. Multiple
components belong in one managed plan from the outset.

Equivalent CLI: `autocarp complete "$PWD" --study-id STUDY --component-id ID
--parameters 'JSON_PARAMETERS' --output completion.json
--delivery-options 'JSON_REQUESTED_PATHS' --json`. Omit delivery options when no
additional named files were requested.

## Multiple components, state preparation or a report

Prefer `complete_workflow` with the entire explicit plan and requested output
paths once. This example shows structure; replace its scientific choices and
component names with the request. It takes flat arguments:

```json
{"workspace":"/absolute/task","plan":{"schema_version":1,"title":"Cell and restitution study","components":[{"id":"pacing","study_id":"cell-pacing","parameters":{"model":"tenTusscherPanfilov","bcl_ms":500,"duration_ms":2000}},{"id":"restitution","study_id":"apd-restitution","parameters":{"model":"tenTusscherPanfilov","bcl_ms":500,"prebeats":5,"nbeats":3,"ci_min_ms":300,"ci_max_ms":500,"ci_step_ms":100}}]},"delivery_options":{"answers":"answer.json","plot_png":"figure.png","plot_csv":"figure.csv","primary_component":"pacing"}}
```

If running, use its same-tool `next_action`; the frozen plan resumes without
starting over. For requested report documents include `report_directory` and
`report_spec` in delivery options. `awaiting_narrative` returns actual facts and a
separate blank template: add your own five-field `narrative` object to the
returned arguments, then resume. Completed means requested files were delivered
and checked. Send a normal text reply; do not rerun or rebuild completed stages.
Omitting delivery options returns all component facts/links without a report
document or implicit index. Analysis may still include vector plot PDFs. Multiple-component file delivery needs your explicit
`primary_component`. Plan/output changes require a separate request; legacy tools
remain available for additional delivery and individual stages.

```sh
autocarp complete-workflow "$PWD" --plan plan.json --delivery-options 'JSON_REQUESTED_PATHS' --json
```

For custom individual-stage control, `manage_workflow` still supports
create/advance/poll/brief/report/export/deliver. Keep every component in one plan
before execution. Do not combine independent manual and managed copies.

For prepared organ execution without a supplied compatible paced state, include
an earlier same-model cell component and set the organ's `initial_state_from`
to that cell's id. Use the actual mesh prefix, explicit `um` coordinates and the
supported DrouhardRoberge model. An uninitialized organ run does not perform
state preparation. Use managed run/replay for the registered paths under
`original/`, `attempts/` and `replay/`. Low-level study execution refuses unregistered writes there;
standalone studies can use fresh directories outside those managed trees. Do
not append manual simulations after the workflow has sealed/snapshotted
originals. On failure, inspect returned status/errors and preserve evidence; do not bypass the failed integrity check.

A completed execution job means simulation, analysis and replay completed.
It does not mean a requested report document exists.

## Deliver the requested files, then reply

For example, a user requesting flat measured answers and trace files can use:

```json
{"workspace":"/absolute/task","options":{"answers":"answer.json","plot_png":"figure.png","plot_csv":"figure.csv","primary_component":"pacing"}}
```

Pass that to `deliver_workflow`. Use the actual primary component; select
`measurements` by actual returned quantity names when a subset is requested.
For a requested report document, also supply `report_directory` and
`report_spec` with the requested paths. Omit them for a request to report a
metric. CLI: `autocarp workflow deliver "$PWD" --delivery-options 'JSON_OPTIONS'
--json`.

If delivery returns `awaiting_narrative`, inspect its actual facts, write your
own JSON with exactly `summary`, `methods`, `results`, `limitations` and
`conclusions`, then run its returned report action. Alternatively pass the five
fields as the typed `narrative` object directly to
`manage_workflow(action="report")`; no narrative file is needed. The core stores
your words in a new versioned source before using the same report composer.
The managed report supplies the exact artifact bindings and valid artifact
roles. Repeat delivery with the same options. Use the returned report action to retain the existing artifact paths and roles.
CLI: `autocarp workflow report "$PWD" --narrative agent-narrative.json --json`,
or `--narrative-json 'JSON_WITH_YOUR_FIVE_FIELDS'` for inline JSON. Never supply
plain text where a five-field JSON narrative is required.

When requested artifacts are complete, send a normal assistant text reply with
links, key quantities and the stated `validation_scope`. Do not call a shell to
announce completion. Execution, source binding, numerical reference acceptance
and physiological validity are separate; say which were actually checked.

## Supplied recording: analyze without simulation

`analyze_recording` takes two flat arguments, with the actual input alias:

```json
{"workspace":"/absolute/task","recording_path":"inputs/vm.igb"}
```

It measures the true IGB clock and whole field, plots node 0, and publishes the
final read-only `completion.json` with component `recording`. Preserve that
name/index; do not wrap it or simulate a protocol described in metadata. For a
custom index filename use `complete_study(recording_path=..., output=...)`.
Use delivery for requested answer/plot paths. Existing source bytes are
preserved. This is source-bound analysis, not physiological validation.

## Scientific rules

- `conduction-velocity` measures without tuning by default. For calibration set
  `converge=1`; set explicit `acceptance.speed_abs_tolerance_m_per_s` when
  requested. Keep target and achieved speed separate; formatted `results.dat`
  alone can hide precision needed for a tolerance decision.
- Cable calibration does not set conductivities in a separate Niederer slab.
- A .pts file has no unit metadata: use the input's stated coordinate unit.
  IGB times come from org_t/inc_t, not dim_t, timedt or a requested endpoint.
- APD90 uses complete pacing windows and starts at the midpoint of adjacent
  **sample times** where ΔVm/Δt is maximal: `(t[i-1] + t[i]) / 2`. This is not
  a 50%-voltage crossing. Prefer the core's measured APD result and complete-
  window count. Do not discard an initial complete recorded window as
  equilibration unless the requested protocol specifies that exclusion. It requires a
  >40 mV Vm excursion and an interpolated 90% repolarization crossing. Subthreshold or
  incomplete responses yield null, never zero. Peak similarity does not prove
  full-state convergence. Supported bench model calcium units are uM.
- Activation is the first interpolated upward threshold crossing over the whole
  field. Unactivated nodes stay unactivated. A partial window or sampled image
  does not establish full-heart activation.
- Restitution pairs APD(n) with preceding DI(n-1), pinned column 6. No captured
  S2 response means no measured DI/APD curve; do not invent points.
- Movies show actual saved frames and sampled volume nodes, not an anatomical
  surface. Disclose playback speed, isotropic conductivities, placeholder fibers
  and other simplifications. Exact replay establishes repeatability only.
- Originals are sealed and snapshotted automatically. Put derived outputs
  outside them. Seals detect accidental edits; they are not an OS sandbox.
- Never publish raw simulator logs/buildinfo. Keep private logs and publish
  source hashes plus minimal extracted evidence.

For individual operations, custom trace nodes, maps, animations, manual report
schemas or low-level execution, read [the scientific reference](references/science-reference.md).
Use those operations when the managed path does not cover the requested work.
