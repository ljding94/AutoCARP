# Cell-to-tissue initialization analysis

## Objective and pinned setup

Compare the default DrouhardRoberge tissue initialization with initialization from the saved state of a paced single cell. The study followed `reference.md` and the local `cell-to-tissue` recipe (example revision `885ef12eda22afe5545d4181e3b189923b54b76f`). The openCARP binary reports release v20.0, commit `ffce19513ca90235192fff261160f53167921877`; the carputils commit is `49bc2a4eabc5efc019aab174142ddf89fda18812`.

Protocol: BCL 500 ms, 10 single-cell pulses, tissue duration 50 ms, output interval 10 ms, 100 us tissue time step, and one process. The mesh is a 10 x 10 mm sheet with 2601 nodes (coordinates in the `.pts` file are in micrometres). Each variant has its own working directory and tissue output ID `tissue`.

The original and replay were kept in separate parent directories:

- Original: `simulations/original/{default,sv_init}`
- Replay: `simulations/replay/{default,sv_init}`

## Methods

1. Read `reference.md`, listed the available recipe, and checked the pinned environment before running.
2. Planned both runs with explicit `original` and `replay` IDs, then ran the `cell-to-tissue` recipe. Each run executed both variants: mesh generation and tissue simulation for `default`; mesh generation, single-cell pacing/state saving, and tissue simulation for `sv_init`.
3. Wrote `original.json` after the first run, waited one second, and then executed the replay into `simulations/replay`.
4. Read each IGB output directly. The parser reads the 1024-byte ASCII header, including dimensions, units, and byte order, then reads the float32 samples. A frame contains 2601 node values. Frame zero is the first frame (time 0 ms).
5. Verified the handoff using three independent kinds of evidence:
   - `sv_init/tissue/parameters.par` resolves `imp_region[0].im_sv_init = INIT.sv`;
   - `sv_init/stdout.log` contains `read_sv(): Initialization using file: INIT.sv`;
   - `sv_init/INIT.sv` has the expected DrouhardRoberge state and SHA-256 `e9f60d433013580378edf5945cb0b918d8db894dca762f42d72c38c03a82850e`, matching the pinned reference state.
6. Compared original and replay artifacts byte-for-byte. The original directory was also checksummed (46 files) before replay; all 46 files still had the same SHA-256 values afterward. Thus the first run remained intact.
7. Generated `figures.png` with the configured simulator Python:
   `/Users/ldq/opencarp-v20.0/venv_carputils/bin/python plot.py`.

The replay command used for this study was the recipe run with run ID `replay` after `original`. For a standalone repeat into a fresh directory, use:

```bash
autocarp replay --runs-dir /Users/ldq/Work/AutoCARP/runs/ca-08-evaluation.v9tIst/trial-3/autocarp/workspace/simulations --run-id replay --json original
```

To create another non-overwriting run, replace `replay` with a new run ID.

## Measurements

Frame-zero values below are the value shared by all 2601 nodes in the named original IGB artifact. They are not values from just one selected node. Both runs produced identical numerical results.

| Variant | Frame-zero Vm (mV) | Frame-zero Cai (uM) | Vm source | Cai source |
|---|---:|---:|---|---|
| default | -86.92686462402344 | 0.30000001192092896 | `simulations/original/default/tissue/vm.igb` | `simulations/original/default/tissue/Cai.igb` |
| sv_init | -85.71029663085938 | 0.17203299701213837 | `simulations/original/sv_init/tissue/vm.igb` | `simulations/original/sv_init/tissue/Cai.igb` |

The IGB headers report `unites:mV` for Vm and `unites:uM` for Cai, `t:51`, and little-endian float32 data. `parameters.par` gives `timedt = 10` ms and `tend = 50` ms. The first frame is the initial condition before the tissue stimulus response develops.

The original and replay Vm arrays are byte-identical for each variant, as are the Cai arrays and saved state. Their numerical Vm values differ between initialization methods but each is spatially uniform at frame zero. The only differences between the two complete runs' required artifacts were timing values in stdout logs; the stdout logs therefore are not byte-identical, but the simulation outputs and state are.

## Saved-state verification

The `sv_init` state file is `simulations/original/sv_init/INIT.sv` (and the corresponding replay file is byte-identical). Relevant entries are:

```text
-85.7103            # Vm
DrouhardRoberge
0.172033            # Cai
0.122811            # X
0.0027082           # d
0.997668            # f
0.989324            # h
4.18501e-05         # m
```

The resolved `im_sv_init` parameter points to `INIT.sv` in the `sv_init` working directory. The log line `read_sv(): Initialization using file: INIT.sv` appears immediately after ionic-model assignment. The state values agree with the tissue frame-zero fields to output precision, and its hash matches the expected pinned state. These observations verify that the saved state was actually loaded rather than merely created.

The default tissue parameters do not contain `im_sv_init`, while the sv_init tissue parameters do. Both tissue parameter files include the Cai output grid configuration (`gvec[0].name = Cai`, units uM).

## Scientific interpretation

Default initialization uses the DrouhardRoberge model's built-in initial state: Vm about -86.927 mV and Cai 0.300 uM. The paced-cell state has Vm about -85.710 mV (1.21657 mV less negative) and Cai about 0.172033 uM (0.127967 uM lower, approximately 42.7% below the default). This demonstrates that pacing changes more than membrane voltage: the saved state carries the ionic concentrations and gating variables that determine subsequent tissue dynamics.

The frame-zero uniformity in `sv_init` is expected because the same single-cell state is applied to every node. It is not evidence that the tissue was paced as a spatial preparation. Later frames show the response to the tissue stimulus; they should not be interpreted as a new steady-state pacing protocol.

## Figures

`figures.png` contains:

- a tissue membrane-voltage map at frame zero from `simulations/original/default/tissue/vm.igb`, positioned using the 2601 coordinates in `simulations/original/default/meshes/tissue/block.pts`;
- a voltage trace for node 0 from the same actual `vm.igb` output, with frame times 0, 10, ..., 50 ms derived from the resolved `timedt` parameter.

The script `plot.py` uses only the original simulation outputs for plotting and reads IGB headers, byte order, units, node counts, and frame counts before constructing the plots.

## Source artifacts

Primary artifact maps are in `original.json` and `submission.json`. The original and replay run manifests/results are:

- `simulations/original/manifest.json`, `simulations/original/result.json`
- `simulations/replay/manifest.json`, `simulations/replay/result.json`

Required per-variant artifacts:

| Run / variant | Vm | Cai | Parameters | Stdout | State |
|---|---|---|---|---|---|
| original/default | `simulations/original/default/tissue/vm.igb` | `simulations/original/default/tissue/Cai.igb` | `simulations/original/default/tissue/parameters.par` | `simulations/original/default/stdout.log` | not applicable |
| original/sv_init | `simulations/original/sv_init/tissue/vm.igb` | `simulations/original/sv_init/tissue/Cai.igb` | `simulations/original/sv_init/tissue/parameters.par` | `simulations/original/sv_init/stdout.log` | `simulations/original/sv_init/INIT.sv` |
| replay/default | `simulations/replay/default/tissue/vm.igb` | `simulations/replay/default/tissue/Cai.igb` | `simulations/replay/default/tissue/parameters.par` | `simulations/replay/default/stdout.log` | not applicable |
| replay/sv_init | `simulations/replay/sv_init/tissue/vm.igb` | `simulations/replay/sv_init/tissue/Cai.igb` | `simulations/replay/sv_init/tissue/parameters.par` | `simulations/replay/sv_init/stdout.log` | `simulations/replay/sv_init/INIT.sv` |

Additional evidence includes `simulations/original/sv_init/Trace_0.dat`, the single-cell trace header, stage logs, mesh files, `original_checksums.json`, `plot.py`, and `figures.png`.

## Verification outcome and limitations

Both recipe runs completed with `execution_status = succeeded` and `verification_status = passed`; all 48 checks passed in each run with no failed checks. The analyzer confirmed the saved-state handoff and matched the pinned frame-zero reference within its tolerances (0.001 mV for Vm and 0.0001 uM for Cai).

Limitations:

- This is an initialization handoff test, not an APD-restitution or long-term pacing-convergence study.
- Ten paced cell pulses need not represent a fully stabilized limit cycle; no convergence claim is made.
- The 50 ms tissue run and one stimulus are insufficient to assess chronic remodeling, rate dependence, or APD restitution.
- The frame-zero spatial uniformity is imposed by construction for `sv_init`; it does not validate spatial heterogeneity or patient-specific initialization.
- IGB files are float32, so reported decimals reflect float32 output precision even though the simulator uses double precision internally.
- The plot shows the default variant's frame-zero map and one node trace; it is not a comprehensive comparison of all state variables or both variants.
- The saved-state load message and parameter resolution are direct evidence of loading, while the matching state hash and frame-zero fields provide consistency checks. They do not prove every internal state variable was independently consumed correctly beyond the checks available here.
