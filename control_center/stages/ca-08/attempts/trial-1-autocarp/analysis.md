# Cell-to-tissue initialization comparison

## Objective and protocol

Compare normal tissue initialization (`default`) with initialization from a
paced cell's saved state (`sv_init`) using the pinned Drouhard–Roberge (DR)
ionic model. The protocol and expected handoff are specified in `reference.md`.
The AutoCARP `cell-to-tissue` recipe used openCARP v20.0 (git
`ffce19513ca90235192fff261160f53167921877`), tutorial revision
`885ef12eda22afe5545d4181e3b189923b54b76f`, and carputils commit
`49bc2a4eabc5efc019aab174142ddf89fda18812`.

Both variants used a 10 x 10 mm, 2601-node tissue, 50 ms tissue output,
`dt = 100 us`, `timedt = 10 ms`, and `spacedt = 1 ms`. For `sv_init`, a
single-cell DR model was paced 10 times at BCL 500 ms and its final state saved.
The tissue was then initialized from that saved state. The `default` tissue
used model defaults without `im_sv_init`. Only the initialization differs;
tissue setup is otherwise shared.

The original run ID is `original`, stored under `simulations/original/`.
A second complete run was made after publishing `original.json` and waiting one
second. Replay used the fresh run ID `replay` under the separate
`simulations/replay/` parent directory.

## Methods

1. Confirmed the pinned environment with AutoCARP's `check_environment` and
   reviewed the plan with `plan_recipe` (model, protocol, variants, artifacts).
2. Ran both variants with `run_recipe`. The mesh, cell-pacing (where relevant),
   and tissue stages all exited successfully. The canonical analyzer reported
   `verification_status = passed` with 48/48 checks passing for **each** run.
3. Inspected `sv_init/INIT.sv`, its SHA-256, the resolved
   `imp_region[0].im_sv_init = INIT.sv` line in `tissue/parameters.par`, and
   the openCARP load message in `sv_init/stdout.log`. The state contains
   `Vm = -85.7103` and `Cai = 0.172033` (units mV and uM respectively) and is
   labelled `DrouhardRoberge`.
4. Read frame zero from the actual IGB files. Each has a 1024-byte ASCII
   header followed by little-endian float32 samples. Both Vm and Cai headers
   describe 2601 nodes and 51 time slices, with time units ms; Vm units are mV
   and Cai units are uM. The analyzed frame zero is t = 0 ms. The measurement
   is spatially uniform over all 2601 nodes (analyzer check).
5. Verified replay integrity by comparing SHA-256 hashes of the original and
   replay Vm, Cai, and INIT.sv artifacts. All corresponding pairs are
   byte-identical. Original files retain their original timestamps and paths;
   replay wrote only into `simulations/replay/`.
6. Created `plot.py` with the configured simulator Python
   (`/Users/ldq/opencarp-v20.0/venv_carputils/bin/python`). It parses the
   IGB headers and binary data, reads the mesh `.pts`/`.elem` files, and plots
   actual simulation output. It splits quadrilateral elements into triangles
   for rendering.

## Measurements (frame zero, t = 0 ms)

| Variant | Vm (mV) | Cai (uM) | Vm source | Cai source |
|---|---:|---:|---|---|
| default | -86.92686462402344 | 0.30000001192092896 | `simulations/original/default/tissue/vm.igb` | `simulations/original/default/tissue/Cai.igb` |
| sv_init | -85.71029663085938 | 0.17203299701213837 | `simulations/original/sv_init/tissue/vm.igb` | `simulations/original/sv_init/tissue/Cai.igb` |

The replay values are identical. Differences (`sv_init - default`) are
+1.21656799316406 mV in Vm and -0.1279670149087906 uM in Cai. Both are
consistent with the pinned references (-86.9269 / 0.3 and -85.7103 / 0.172033)
within tolerances of 0.001 mV and 0.0001 uM respectively.

## Saved-state load evidence

- State: `simulations/original/sv_init/INIT.sv`
- SHA-256:
  `e9f60d433013580378edf5945cb0b918d8db894dca762f42d72c38c03a82850e`
  (matches the pinned fixture; replay has the same hash).
- Resolved configuration in
  `simulations/original/sv_init/tissue/parameters.par`:
  `imp_region[0].im_sv_init = INIT.sv`
- Load line in `simulations/original/sv_init/stdout.log`:
  `read_sv(): Initialization using file: INIT.sv`
- Replay independently has the same configuration and load message in
  `simulations/replay/sv_init/`.

## Interpretation

The frame-zero tissue values differ because `sv_init` replaces DR model
defaults with the paced cell's saved state vector. In particular, the tissue
starts about 1.22 mV more depolarized and with about 43% lower cytosolic
calcium than the default-initialized tissue. The saved-state Vm/Cai values and
the measured frame-zero tissue values agree to output precision, and the log
confirms openCARP actually loaded `INIT.sv`. This is direct evidence of the
cell-to-tissue state handoff, not merely the presence of a state file.

The trace in `figures.png` shows that these initial conditions lead to
different voltage trajectories over the 50 ms tissue simulation. The map
shows the uniform initial saved-state Vm across the sheet.

## Limitations

- This study tests the initialization handoff over a 50 ms tissue run. It does
  not establish APD restitution, long-term pacing convergence, or steady-state
  beat-to-beat behavior.
- Ten paced cell pulses do not by themselves prove convergence to a limit
  cycle; frame zero does not identify which phase of an action potential was
  captured.
- Vm and Cai are uniform at frame zero, so this initialization test does not
  exercise spatial heterogeneity or wavefront propagation from a localized
  stimulus.
- Byte-identical replay supports reproducibility in this pinned local
  environment, not portability across simulator versions, compilers, or
  hardware.

## Artifact index

- Required original artifact map: `original.json`
- Full machine-readable results: `simulations/original/result.json` and
  `simulations/replay/result.json`
- Run manifests/stage status: `simulations/original/manifest.json` and
  `simulations/replay/manifest.json`
- Submission map: `submission.json`
- Plotting script and image: `plot.py`, `figures.png`
- Original and replay variant files: `simulations/original/{default,sv_init}/`
  and `simulations/replay/{default,sv_init}/`
