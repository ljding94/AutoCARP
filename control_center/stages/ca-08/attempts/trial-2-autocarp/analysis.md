# Cell-to-tissue initialization comparison

## Objective and protocol

I compared default tissue initialization with initialization from a paced
single-cell saved state using the pinned openCARP **DrouhardRoberge** model.
The pinned recipe (`cell-to-tissue`) uses a 10 x 10 mm tissue sheet, BCL 500 ms,
10 single-cell pacing pulses, tissue duration 50 ms, output interval 10 ms,
and one process. The tissue mesh contains **2,601 nodes** and 2,500 quadrilateral
elements. The IGB files contain 51 frames (0 through 50 ms inclusive).

The pinned reference is `reference.md` in this workspace; it pins openCARP
v20.0 commit `ffce19513ca90235192fff261160f53167921877`, experiment commit
`885ef12eda22afe5545d4181e3b189923b54b76f`, and carputils commit
`49bc2a4eabc5efc019aab174142ddf89fda18812`.

## Methods

1. I called `list_recipes` and `check_environment` through the AutoCARP MCP
   server. The environment was ready; the configured simulator Python is
   `/Users/ldq/opencarp-v20.0/venv_carputils/bin/python` and the openCARP
   binary is `/Users/ldq/opencarp-v20.0/root/usr/local/lib/opencarp/bin/openCARP`.
2. I planned and ran the `default` and `sv_init` variants with run ID
   `original-run` (500 ms BCL, 10 pulses). Both stages completed successfully.
3. Before the repeat, I published `original.json` containing the two original
   variant artifact maps. I waited one second, then took a SHA-256 snapshot of
   all 46 files in the original run (`original.sha256.json`).
4. I replayed the saved manifest into a fresh run directory, `replay-run`,
   using the installed AutoCARP CLI (commands below). I then ran the analyzer
   on that fresh directory.
5. I copied the original variant directories into the dedicated parent
   `original/` and the replay variant directories into `replay/`, preserving
   the raw run directories under `simulations/` as well. `original/` and
   `replay/` are the artifact maps in `submission.json`.
6. I read frame zero directly from the IGB payload as little-endian float32,
   using the IGB header for node/frame dimensions and units. I also checked
   uniformity across all 2,601 nodes. The figures and measurements therefore
   come from the actual `vm.igb` and `Cai.igb` outputs, not from the summary
   fixture.

### Repeat commands

The exact repeat commands, with the AutoCARP build's `bin` directory on PATH,
were:

```bash
PATH=/Users/ldq/Work/AutoCARP/runs/ca-08-build.pxykEb/venv/bin:$PATH \
  autocarp replay \
  --runs-dir /Users/ldq/Work/AutoCARP/runs/ca-08-evaluation.v9tIst/trial-2/autocarp/workspace/simulations \
  --run-id replay-run --json -- original-run

PATH=/Users/ldq/Work/AutoCARP/runs/ca-08-build.pxykEb/venv/bin:$PATH \
  autocarp analyze \
  /Users/ldq/Work/AutoCARP/runs/ca-08-evaluation.v9tIst/trial-2/autocarp/workspace/simulations/replay-run \
  --json > /tmp/replay-analysis.json
```

## Measurements (frame zero, t = 0)

| Variant | Vm (mV) | Cai (uM) | Nodes | Frame-zero spatial field |
|---|---:|---:|---:|---|
| default | **-86.92686462402344** | **0.30000001192092896** | 2,601 | uniform |
| sv_init | **-85.71029663085938** | **0.17203299701213837** | 2,601 | uniform |

The replay produced exactly the same float32 Vm and Cai values. The pinned
analyzer reports **48/48 checks passed, 0 failed, 0 warnings** for each run
(execution `succeeded`, verification `passed`). The reference tolerances are
0.001 mV for Vm and 0.0001 uM for Cai. Measured Vm/Cai are within those
tolerances of the pinned reference values (default -86.9269 mV and 0.3 uM;
sv_init -85.7103 mV and 0.172033 uM).

### Saved-state load verification

The saved state was present and actually loaded:

- `sv_init/INIT.sv` (in each variant directory) has SHA-256
  `e9f60d433013580378edf5945cb0b918d8db894dca762f42d72c38c03a82850e`,
  matching the pinned expected hash.
- The resolved tissue parameter file sets
  `imp_region[0].im_sv_init = INIT.sv` (line 52 of
  `sv_init/tissue/parameters.par`).
- `sv_init/stdout.log` contains
  `read_sv(): Initialization using file: INIT.sv`, confirming openCARP loaded
  the state. It also contains the single-cell save line
  `save_sv(): Saving state vector to file: INIT.sv`.
- The state file contains `DrouhardRoberge`, `Vm = -85.7103`, and
  `Cai = 0.172033`. These agree with the sv_init tissue frame-zero values to
  3.37e-6 mV and 2.99e-9 uM (float32 roundoff).
- The default parameters contain no `im_sv_init`, and its log contains no
  `read_sv()` load line, as expected for default initialization.

### Original-run integrity and replay reproducibility

The 46 pre-replay SHA-256 entries for the original run still match after the
repeat; no original file was removed or modified. The replay was written to
`simulations/replay-run`, whose manifest records `replay_of: original-run`.
The original and replay `vm.igb`, `Cai.igb`, `parameters.par`, and `INIT.sv`
files are byte-identical. Standard output logs match after normalizing
wall-clock timing fields (mesh/ODE timings naturally vary between runs).

## Source artifacts

The submission paths point into the grouped directories. Key sources are:

- Original default: `original/default/tissue/vm.igb`,
  `original/default/tissue/Cai.igb`,
  `original/default/tissue/parameters.par`, `original/default/stdout.log`.
- Original sv_init: `original/sv_init/tissue/vm.igb`,
  `original/sv_init/tissue/Cai.igb`,
  `original/sv_init/tissue/parameters.par`, `original/sv_init/stdout.log`,
  `original/sv_init/INIT.sv`.
- Replay equivalents are under `replay/` with the same relative layout.
- `original/result.json` and `replay/result.json` contain the full 48-check
  verification results; their manifests are alongside them.
- `original.json` is the pre-repeat publication of the original artifact map.
- `verification.json` is the independent check summary, including frame-zero
  measurements and original-integrity verification.
- `figures.png`, generated by `plot.py`, shows frame-zero Vm maps for both
  variants and the node-1300 (sheet center, 5 mm x 5 mm) Vm trace from the
  actual IGB outputs.

## Scientific interpretation

The two variants start the tissue from different, internally consistent
initial conditions. The default tissue starts at the model's default
transmembrane potential (-86.9269 mV) and intracellular calcium (0.3 uM).
The `sv_init` tissue starts at the state saved after ten 500-ms single-cell
paces (-85.7103 mV and 0.172033 uM). The difference is about +1.2166 mV in Vm
and -0.1280 uM in Cai for sv_init relative to default. The equality between
the saved-state values and the sv_init tissue frame-zero values, together with
the `read_sv()` log line, directly demonstrates that the saved state was
loaded in place of the model defaults. The uniform frame-zero fields are
expected because every node receives the same initial state; this experiment
is an initialization handoff test.

## Limitations

- The 50-ms tissue run probes initialization and the beginning of the response;
  it does **not** establish long-term pacing convergence or APD restitution.
- Frame zero alone cannot identify the phase of the paced beat represented by
  the saved state. The state is consistent with the end of the 5-s, 10-pulse
  single-cell protocol, but this is not proof of a unique steady state.
- The initial fields are spatially uniform by construction, so this comparison
  does not test spatial heterogeneity, conduction, or wavefront propagation.
- Results apply to the pinned DrouhardRoberge model, mesh, stimulus protocol,
  and openCARP/carputils versions; they should not be generalized to other
  ionic models or pacing protocols without new verification.
- Log timings differ between original and replay because they are wall-clock
  measurements; the scientific binary outputs are nevertheless identical.
