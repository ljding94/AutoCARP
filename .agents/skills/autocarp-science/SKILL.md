---
name: autocarp-science
description: Run openCARP studies with autocarp workflow create/advance/poll/brief/export or matching MCP actions. Analyze existing IGB with recording-bundle. Export the requested evidence index with the core; do not hand-write it. Covers cell, restitution, tissue/CV and prepared-organ workflows.
---

# AutoCARP scientific workflow

Respect the researcher's model, protocol, scale and scientific question. Never
substitute a model or experiment without approval. Call `list_studies` for the
pinned catalog, parameter schemas and supported models. Unsupported work stops
with a concrete explanation; a nearby supported example is not a substitute.

## Complete a study with managed execution

Choose the execution path **before creating simulation output**. For supported
new studies, including a single cell component, use the managed workflow rather
than assembling separate simulator/analysis/index scripts. CLI and MCP use the
same Python core. If using shell tools, start with this sequence:

```sh
autocarp studies --json
# Write plan.json with the requested component IDs, model and parameters.
autocarp workflow create "$PWD" --plan plan.json --json
autocarp workflow advance "$PWD" --json
# Poll the returned job until it finishes; read status and next_action.
autocarp workflow poll "$PWD" --wait 30 --json
autocarp workflow brief "$PWD" --json
# Set output to the researcher's requested index filename; do not write it yourself.
autocarp workflow export "$PWD" --export-options '{"output":"requested-index.json"}' --json
```

Use the researcher's workspace root when original/ paths are specified there;
reserved workflow output paths must still be fresh. Read the brief, verify
requested quantities/units, and export the index as the final artifact step.
Keep any additional explanations in a separate file; preserve the exported index
as written instead of adding hand-built metadata. Request a report only when
the researcher asks for one, and create it before export as described below.

For **provided-recording analysis**, skip simulation and workflow creation:

```sh
autocarp science recording-bundle "$PWD/inputs/vm.igb" \
  --options '{"workspace":"/absolute/current/workspace","output":"requested-index.json"}' --json
```

Use the actual supplied input alias, actual absolute workspace, and requested
index filename. The helper produces exact measurements, node-0 trace and index;
do not manually reconstruct them. Add custom analysis separately when requested.

The equivalent MCP path uses `manage_workflow` for create/advance/poll/brief and
export, or `analyze_output(operation="recording-bundle",...)` for provided data:

1. **Create** an absolute workspace with a frozen plan. Choose parameters from
   the user's request and catalog, not from this example:

   ```json
   {"action":"create","workspace":"/absolute/study","plan":{"schema_version":1,"title":"Requested cell study","components":[{"id":"pacing","study_id":"cell-pacing","parameters":{"model":"tenTusscherPanfilov","bcl_ms":500,"duration_ms":2000}}]}}
   ```

   A component has `id`, `study_id`, `parameters`, optional `initial_state_from`
   and optional `acceptance`. Prepared organ-pacing requires an absolute CARP
   mesh prefix (.pts/.elem/.lon), explicit um coordinates, and DrouhardRoberge.
   To transfer a paced state, use `initial_state_from` naming an earlier cell
   with the same model. Do not supply a second initial-state parameter.

2. **Advance** once with `action="advance"`, `workspace`, `timeout_s=900`,
   `budget_s=3600`. It returns immediately after launching a detached worker
   for all run, analysis/figures and replay stages. The worker survives the
   calling shell or MCP request closing. Do not launch a second simulation or
   build your own background shell/polling framework.

3. **Poll** using the response's `next_action`: `action="poll"`, `workspace`,
   `since_revision`, `wait_s=30`. This waits for a change instead of producing
   many short tool calls. Repeat only while queued/running. A failed or
   interrupted job is not success. Inspect `status`; `recover` refuses a live
   simulation. Explicit `retry=true` preserves failed attempts in fresh paths.
   Changing the scientific protocol requires a fresh workspace.

4. **Brief** with `action="brief"`, `workspace`. It returns compact measured
   quantities, units, exact source paths, resolved parameters, replay evidence,
   scientific warnings, and the small narrative template. Inspect the figures
   and use these facts directly. Do not retype rounded values or reimplement
   APD/activation parsing when the shared measurements are available.

5. **Write your own narrative** to the returned `narrative_path`. Its JSON has
   exactly five fields:

   ```json
   {"summary":"Your study-specific abstract.","methods":["Your actual protocol and methods."],"results":["Your measured findings with units."],"limitations":["The actual scientific limits."],"conclusions":["Your evidence-supported interpretation."]}
   ```

   Then call `manage_workflow(action="report", workspace=..., narrative_path=...)`.
   The core fills actual artifact paths and exact value bindings and creates a
   fresh HTML/PDF version. It generates no scientific narrative. Do not manually
   copy a large claim/artifact registry or delete an earlier report to retry.
   Fix narrative/preflight issues without rerunning successful simulations.

6. **Export the artifact index** with `manage_workflow(action="export", workspace=...,
   export_options={...})`. This writes the actual file paths, resolved parameter
   references, measurement units/pointers, primary figure, original snapshot,
   replay outputs and available report paths. Use this instead of hand-copying
   a registry or retyping quantities. Options:

   ```json
   {"output":"requested-index.json","primary_component":"slab","component_aliases":{"cell":"heart-cell"},"require_replay":true,"require_report":true}
   ```

   Choose the filename, primary plot component and role aliases from the
   researcher's deliverable request; the example is not a prescribed study.
   Single-component studies do not need primary_component. `measurements` can
   select an explicit list of actual unambiguous quantities from `brief`.
   The output must be fresh. Export reports artifact completeness only;
   independent numerical and physiological acceptance remain separate.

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
