---
name: autocarp-science
description: Run pinned openCARP cell pacing, APD restitution, conduction-velocity, 3D tissue studies, and bounded prepared-organ pacing, or measure and plot actual cell, tissue, and organ outputs. Use for APD, calcium, propagation, activation maps, IGB timing, mesh units, replay, and source-backed scientific reports.
---

# AutoCARP scientific workflow

Respect the requested model, protocol, and scale. Never run a substitute model
or experiment without explicit approval. An unsupported request ends with an
explanation and the missing capability. Do not use a nearby supported case as
an unsolicited demonstration.

## Prefer managed workflows for a complete study

For a study that needs simulation, analysis, replay and a report, call
`manage_workflow` with actions `create`, `run`, `analyze`, `replay`, `context`,
then `report`. Each action also exists as `autocarp workflow ACTION WORKSPACE`.
The workspace must be absolute. `create` takes an agent-chosen plan:

```json
{"schema_version":1,"title":"My study","components":[
  {"id":"cell","study_id":"cell-pacing","parameters":{"model":"DrouhardRoberge","bcl_ms":400,"duration_ms":1600}},
  {"id":"heart","study_id":"organ-pacing","initial_state_from":"cell","parameters":{"mesh_prefix":"/absolute/mesh/heart","coordinate_unit":"um","duration_ms":200}}
]}
```

Use `list_studies` for parameter schemas. Do not copy example choices over the
user's requested protocol. A state dependency requires the same model and an
earlier cell component. Unsupported models stop before execution.

The core records resolved parameters and canonical output paths, seals completed
simulation folders, puts measurements in `analysis/` and plots in `figures/`, and
snapshots `original/` before replay. Never add metadata or figures inside a sealed
simulation tree. A checksum detects shell edits too; this is integrity checking,
not operating-system write isolation. Checkpoint actions are idempotent after
success. Use `status` after interruptions; `recover` refuses a live process.
An explicit `retry=true` preserves failed attempts in fresh directories. Change
protocols by creating a new workspace. Replay success proves repeatability only.
For CV acceptance, declare `acceptance.speed_abs_tolerance_m_per_s` in the plan;
never replace the requested target with the measured value. A cable calibration
is separate from the Niederer slab; its conductivities are not applied to it.

`context` returns real artifact paths, exact evidence-bound claims and a report
template with blank narrative. Inspect the JSON measurements and figures, write
your own scientific interpretation, and save `report-spec.json` directly in the
workspace. `report` preflights it and creates a fresh report version automatically.
For custom/manual workflows, `check_report` (CLI `autocarp report-check SPEC
--output FRESH --json`) checks multiple binding issues without rendering or
changing simulations. Fix the spec, not the source measurements. Rendering
readiness is separate from spec validity; neither establishes scientific validity.

## Execute a study

Call `list_studies` for the pinned study catalog and defaults. Prepared organ-pacing requires mesh_prefix with .pts/.elem/.lon in explicit um coordinates. Its isotropic DrouhardRoberge demonstration optionally accepts a compatible initial_state file. It is not physiological validation. `run_study`
requires a fresh absolute output_dir, study_id, and optional parameters.
`replay_study` takes original_dir and a fresh output_dir, reuses the recorded
configuration, and automatically records before/after original file hashes.

The same commands are available through the installed CLI:

```bash
autocarp studies --json
autocarp study cell-pacing --output /absolute/fresh/study --parameters '{"model":"tenTusscherPanfilov","bcl_ms":500,"duration_ms":2000}' --json
autocarp study-replay /absolute/fresh/study --output /absolute/fresh/replay --json
```

Study execution and independent scientific acceptance are separate. A study
manifest with verification_status=unverified does not establish reference
agreement, convergence, or physiological validity. Inspect the outputs and
state limitations. The existing verified cell-to-tissue comparison uses the
separate autocarp-researcher skill.

## Measure actual outputs

`analyze_output` accepts operation, path, and options. The CLI equivalent is
`autocarp science OPERATION PATH --options 'JSON' --json`.

| Operation | Path | Options |
| --- | --- | --- |
| igb-info | vm.igb or another IGB | none |
| igb-trace | IGB | node (zero-based, default 0) |
| cell-metrics | bench *_header.txt | bcl_ms, quantity (Vm or Cai) |
| restitution-summary | bench *_APD_restitution.dat or *_AP_stats.dat | none |
| cv-summary | tuneCV results.dat | none |
| mesh-info | mesh .pts | coordinate_unit (um or mm, required) |
| speed | Vm IGB | points_path, node_a, node_b, coordinate_unit |
| activation | Vm IGB | output (fresh JSON path), threshold_mv (default 0) |
| plot | IGB or bench header | output_prefix (fresh absolute stem), node, quantity |

Use these operations to obtain measurements and source hashes. `plot` writes
a PNG, vector PDF, plotted CSV, and JSON sidecar binding the plot to its source.
Use the configured simulator Python when additional analysis is necessary.

## Scientific interpretation

- IGB frame times are org_t + frame * inc_t, with unites_t checked. `dim_t`
  is not the per-frame interval. Simulator `timedt` controls nodal output;
  `spacedt` controls spatial fields. Neither replaces the actual IGB header.
- A .pts file contains no unit metadata. Take coordinate units from the
  pinned study/input manifest and state them explicitly. Never infer them
  from filename alone. Report distances in mm and velocities in m/s.
- cell-metrics computes complete-beat APD90 from maximum dV/dt to a linearly
  interpolated 90% repolarization crossing using the beat-start baseline.
  State that definition. A missing repolarization yields no APD90.
- For restitution curves, pair APD(n) with preceding DI(n-1), column 6 of
  the pinned bench table. DI(n), column 5, follows the current AP and is a
  different quantity. The parser preserves that difference.
- Report pacing duration, BCL, beat count, and measured differences. A small
  change in one peak is not proof that the full state vector converged.
- Point-to-point speed is a CV estimate only for an appropriate geometry and
  propagation direction. Activation thresholds and sampled time resolution
  affect the estimate. Unactivated nodes remain unactivated, never zero-time.
- An anatomical mesh does not establish physiological validation. Disclose
  isotropic conductivities, placeholder fibers, coarse discretization,
  partial activation windows, and any other simplifications.
- Link methods, quantities, units, raw sources, figures, source-bound plot
  sidecars, and replay evidence in the final analysis. Check figure timing
  against the IGB header before presenting it.

## Figures and saved-frame movies

Use `analyze_output` or `autocarp science OPERATION PATH --options 'JSON' --json`.
New outputs require a fresh absolute `output_prefix` (without extension):

| Operation | Path | Additional options |
| --- | --- | --- |
| plot-restitution | bench *_APD_restitution.dat | none; plots captured P rows versus preceding DI |
| plot-cv | tuneCV results.dat | target_m_per_s (optional reference line) |
| plot-activation | Vm IGB | points_path (.pts), coordinate_unit (um/mm), threshold_mv (default 0) |
| animate | Vm IGB | points_path, coordinate_unit, fps (default 10), frame_stride (positive integer, default 1) |

Each writes PNG/PDF/CSV/JSON; `animate` also writes GIF. `plot-cv` reads the
sibling `table.dat` CV column for actual zero-based tuning iterations when
available, recording both hashes. A lone `results.dat` is labeled a summary
result, never an iteration history. Maps and movies sample up
to 8,000 actual mesh nodes using a recorded seed. This is a volume point cloud,
not an epicardial surface. Activation uses the real IGB clock and leaves nodes
that never cross gray/unactivated. Movie playback uses saved frames only, with
no interpolation; the sidecar records exact selected frames/times. Its PNG is
the final selected frame. Source hashes, geometry hashes, units and sample IDs
are saved in the sidecar. Keep these beside the figure when sharing it.

A cable conductivity calibration and a separate Niederer slab retain their own
protocols. Do not imply the cable conductivities were applied to the slab unless
the resolved slab inputs actually establish that change.

## Assemble your study report

Write the scientific narrative yourself after inspecting actual measurements.
Use `create_report` with `spec_path` and a fresh `output_dir`, or:

```bash
autocarp report /absolute/workspace/report-spec.json --output /absolute/workspace/report --json
```

The optional reporting dependency is `AutoCARP[reports]` (reportlab 4.4.5).
A separate Python with that dependency can be selected with
`AUTOCARP_REPORT_PYTHON`. The configured scientific Python is also supported.
Do not install dependencies during a bounded evaluation; report missing setup.

Report JSON schema_version=1 has these exact top-level fields:

- `schema_version`: 1; `title`: string; `study_type`: cell, tissue or organ;
  `summary`: your study-specific abstract string.
- `methods`, `results`, `limitations`, `conclusions`: nonempty arrays of your
  paragraphs. State exact protocols, units, measured outcomes, replay results
  and the limits of the conclusions. Do not claim independent validation merely
  because simulation or report generation succeeded.
- `artifacts`: array of `{id,label,path,role}`. IDs are unique simple identifiers;
  paths are relative to the report-spec directory and must stay within it.
  Roles: figure (PNG), animation (GIF), measurement/run-manifest/replay-evidence
  (JSON), source (JSON/CSV/PDF). Include at least a figure, measurement JSON,
  run manifest and replay-evidence JSON. Include plot CSV/sidecars and each
  component's manifest as source artifacts for an inspectable report.
- `claims`: array of `{label,value,unit,source_id,pointer}`. `source_id` is an
  artifact ID for a JSON file; `pointer` is its RFC6901 field path. Read `value`
  from that file programmatically, preserving its exact value/type; do not
  retype rounded measurements. Units must be explicit (use `1` or `boolean`
  for dimensionless quantities). Arrays are allowed. Example:

```python
metrics = json.loads(Path('analysis/pacing-vm.json').read_text())
claim = {'label': 'Last complete-beat APD90',
         'value': metrics['last_beat']['apd90_ms'], 'unit': 'ms',
         'source_id': 'pacing-vm', 'pointer': '/last_beat/apd90_ms'}
```

The assembler rejects mismatched values, nonfinite JSON, invalid paths and
existing output directories. It preserves the agent-written spec as report.json
and copies declared assets into a portable folder with report.html, report.pdf
and provenance.json. The report has `scientific_verification=not_performed` in
its provenance: binding a claim checks consistency with the referenced JSON;
an independent checker must still recompute its measurements from raw outputs.
Never include raw simulator logs in report assets. Preserve logs privately and
publish source hashes plus minimal extracted booleans for state-load evidence.
