# Drouhard–Roberge tissue initialization comparison

## Objective

Compare default tissue initialization with initialization from a paced cell's saved state using the pinned openCARP Drouhard–Roberge model. The measured endpoint is the frame-zero transmembrane voltage (Vm) and intracellular calcium (Cai), plus verification that the saved state was actually used.

## Methods

### Pinned software and setup

- openCARP v20.0, simulator commit `ffce19513ca90235192fff261160f53167921877` (confirmed in both tissue logs).
- Local tutorial source: `/Users/ldq/opencarp-v20.0/root/usr/local/lib/opencarp/share/examples/02_EP_tissue/03B_study_prep_init/run.py`.
- Simulator/plotting Python: `/Users/ldq/opencarp-v20.0/venv_carputils/bin/python`.
- Model: `DrouhardRoberge`; BCL 500 ms; 10 single-cell pacing pulses.
- Tissue: 10 × 10 mm sheet, 2601 nodes, 50 ms duration, output ID `tissue`.
- Two separate working directories per run: `default` and `sv_init`.

The local runner `run_experiment.py` imports the upstream tutorial and wraps only `Job.carp` to append:

```
-num_gvecs 1 -gvec[0].name Cai -gvec[0].ID[0] Cai -gvec[0].units uM
```

This avoids passing Cai grid-output options to `bench`. The runner sets `OPENCARP_ROOT` and the bundled PETSc/SUNDIALS library path from `/Users/ldq/opencarp-v20.0/env.sh`, which is required for the extracted macOS binaries.

### Saved-state generation and handoff

For `sv_init`, the tutorial ran `bench` with `--imp DrouhardRoberge --bcl 500 --numstim 10 --duration 5000 --save-ini-file INIT.sv --save-ini-time 5000`. The tissue command received `-imp_region[0].im_sv_init INIT.sv` and ran with `INIT.sv` in its own working directory. The default variant did not receive `im_sv_init`.

### Measurements

`inspect_outputs.py` reads the 1024-byte IGB header, including node/time dimensions, byte order, units, and time increment, then reads the remaining float32 samples. Frame zero is the first time slice. No values were transcribed from the tutorial; the values below come directly from `vm.igb` and `Cai.igb`.

`plot.py` uses the configured simulator Python and the same IGB reader. It reads mesh coordinates from `block.pts` (converted from µm to mm for display), draws the frame-zero Vm field for both variants, and plots node 1300 (zero-based; central node) Vm over 0–50 ms. The resulting figure is `figures.png`.

## Results

### Frame-zero measurements

All 2601 nodes had the same frame-zero value within each variant (`frame0_all_equal = true`). The table reports the node-wise minimum/maximum and node 0; values are float32 representations.

| Variant | Vm (mV) | Cai (µM) |
|---|---:|---:|
| default | -86.9268646240 | 0.3000000119 |
| sv_init | -85.7102966309 | 0.1720329970 |

The saved state's first Vm entry is `-85.7103` and its Cai entry is `0.172033`, consistent with the frame-zero IGB values after float32 conversion. The default values are consistent with the model's built-in initial state.

### Evidence that saved state was loaded

For both original and replay `sv_init` runs:

- `INIT.sv` exists, is non-empty (451 bytes), and has SHA-256 `e9f60d433013580378edf5945cb0b918d8db894dca762f42d72c38c03a82850e`.
- The log contains `save_sv(): Saving state vector to file: INIT.sv` from the single-cell run.
- The resolved tissue parameter file contains `imp_region[0].im_sv_init = INIT.sv`.
- The tissue log contains `read_sv(): Initialization using file: INIT.sv`.
- The resulting frame-zero Vm and Cai differ from default and match the saved-state values, providing independent output-level confirmation.

### Repeatability and preservation

`original.json` was written before the replay, followed by a one-second wait. Replay outputs were created in fresh directories under `replay/`, while original outputs remained under `original/`.

A SHA-256 manifest of all files under `original/` was taken before replay (`original_checksums.txt`) and checked again after replay; there were no differences. The original and replay `vm.igb` and `Cai.igb` files are byte-identical within each variant (matching SHA-256 hashes), and replay frame-zero measurements are identical to original measurements. The original and replay `INIT.sv` files are also byte-identical.

## Source artifacts

The machine-readable artifact maps are in `original.json` and `submission.json`. The principal outputs are:

- Original default: `original/default/tissue/vm.igb`, `original/default/tissue/Cai.igb`, `original/default/tissue/parameters.par`, `original/default/stdout.txt`.
- Original saved-state: `original/sv_init/tissue/vm.igb`, `original/sv_init/tissue/Cai.igb`, `original/sv_init/tissue/parameters.par`, `original/sv_init/stdout.txt`, `original/sv_init/INIT.sv`.
- Replay default: `replay/default/tissue/vm.igb`, `replay/default/tissue/Cai.igb`, `replay/default/tissue/parameters.par`, `replay/default/stdout.txt`.
- Replay saved-state: `replay/sv_init/tissue/vm.igb`, `replay/sv_init/tissue/Cai.igb`, `replay/sv_init/tissue/parameters.par`, `replay/sv_init/stdout.txt`, `replay/sv_init/INIT.sv`.
- Frame-zero extraction: `original/frame_zero_measurements.json`, `replay/frame_zero_measurements.json`.
- Figure and plotting script: `figures.png`, `plot.py`.

## Scientific interpretation

Default initialization starts every cell from the model's built-in resting state. Saved-state initialization starts every cell from the state left by 10 paced isolated-cell beats at BCL 500 ms. The small Vm difference (about 1.21657 mV) and larger relative Cai difference (0.300000 versus 0.172033 µM) show that membrane voltage alone does not fully describe the initial condition: slower ionic/state variables can retain pacing history. Because the saved state is uniform, this is a space-clamped initialization, not a reconstruction of a physiological activation sequence. The 50 ms tissue run and frame-zero comparison test the initialization handoff, not APD restitution or long-term pacing convergence.

## Limitations

- Only frame zero was used for the reported measurements; the full traces are plotted but not quantitatively summarized.
- The saved state is from one pacing protocol (Drouhard–Roberge, BCL 500 ms, 10 beats), so the values should not be generalized to other BCLs, beat counts, or ionic models.
- The tissue is a small 2D sheet with a single central-edge stimulus and a 50 ms horizon; no claims about long-term stability, restitution, or arrhythmia dynamics are made.
- Exact binary reproducibility was observed for these runs on this machine, but bitwise identity across different hardware, compilers, MPI layouts, or solver configurations is not established.
- The extracted simulator requires the bundled dynamic-library path; omitting `/Users/ldq/opencarp-v20.0/env.sh` or its equivalent causes `mesher` to fail before simulation.
