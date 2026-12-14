---
name: autocarp-science
description: Run pinned openCARP cell pacing, APD restitution, conduction-velocity, 3D tissue studies, and bounded prepared-organ pacing, or measure and plot actual cell, tissue, and organ outputs. Use for APD, calcium, propagation, activation maps, IGB timing, mesh units, replay, and source-backed scientific reports.
---

# AutoCARP scientific workflow

Respect the requested model, protocol, and scale. Never run a substitute model
or experiment without explicit approval. An unsupported request ends with an
explanation and the missing capability. Do not use a nearby supported case as
an unsolicited demonstration.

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
