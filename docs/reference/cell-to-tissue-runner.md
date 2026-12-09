# Cell-to-tissue runner (CA-03)

The CA-03 runner turns the pinned CA-02 recipe into a two-variant comparison run
with a versioned manifest, explicit subprocess stages, logs, status inspection,
and replay. It owns execution only. CA-04 owns `result.json`, measurement parsing,
and scientific verification.

## CLI

All commands use AutoCARP's `uv` environment. The simulator and carputils live in
their own environment, so pass their paths (or set the corresponding
`AUTOCARP_*` variables) explicitly:

```bash
export AUTOCARP_OPENCARP_ROOT=/Users/ldq/opencarp-v20.0/root/usr/local/lib/opencarp
export AUTOCARP_CARPUTILS_PYTHON=/Users/ldq/opencarp-v20.0/venv_carputils/bin/python
export AUTOCARP_CARPUTILS_SETTINGS=$HOME/.config/carputils/settings.yaml

uv run --locked autocarp plan --json
uv run --locked autocarp run --json --runs-dir runs/ca-03-demo --run-id <run-id>
uv run --locked autocarp status <run-id> --runs-dir runs/ca-03-demo --json
uv run --locked autocarp replay <run-id> --runs-dir runs/ca-03-demo --json
```

`plan` is side-effect free: it validates the pinned example and carputils hashes,
probes `openCARP -buildinfo`, and asks the pinned upstream `run.py` for its
resolved stage commands. It does not create a run directory or launch a
simulation.

`run` resolves the plan again, creates `runs/<run-id>/`, writes
`manifest.json` before launching anything, and updates it after every stage.
`status` reads the manifest from a fresh CLI invocation and reports stage
outcomes plus artifact presence. `replay` reads the saved plan from
`manifest.json`, creates a fresh run ID, and never modifies the original run.

Useful options: `--model` (only `DrouhardRoberge` is pinned), `--bcl`, `--npls`,
`--stage-timeout`, `--opencarp-root`, `--carputils-python`,
`--carputils-settings`, `--example`, `--runs-dir`, and `--run-id`.

## Run layout

```text
runs/<run-id>/
├── manifest.json                  # CA-03-owned, schema_version 1
├── default/
│   ├── stdout.log                 # concatenated stage stdout
│   ├── stderr.log
│   ├── stages/
│   │   ├── mesh.stdout.log / mesh.stderr.log
│   │   └── tissue.stdout.log / tissue.stderr.log
│   ├── meshes/tissue/block.*      # mesher output
│   └── tissue/                    # openCARP -simID tissue
│       ├── parameters.par
│       ├── electrics.log
│       ├── vm.igb
│       └── Cai.igb
└── sv_init/
    ├── stdout.log / stderr.log
    ├── stages/
    │   ├── mesh.* / cell.* / tissue.*
    ├── INIT.sv                    # single-cell saved state
    ├── Trace_0.dat
    ├── DrouhardRoberge_trace_header.txt
    ├── meshes/tissue/block.*
    └── tissue/
        ├── parameters.par
        ├── electrics.log
        ├── vm.igb
        ├── Cai.igb
        └── DrouhardRoberge_bcl_500ms.txt
```

`variants.<variant>.artifacts` in the manifest maps the contract keys
(`parameters`, `electrics_log`, `stdout`, `stderr`, `vm`, `cai`, and for
`sv_init` `state`, `cell_trace`, `cell_trace_header`, `cell_fout`) to paths
relative to the run root.

## Manifest v1

Top-level fields include:

- `schema_version: 1`, `recipe_id: "cell-to-tissue"`, and `run_id`.
- `execution_status`: `running`, `succeeded`, `failed`, or `interrupted`.
- `recipe`: example revision `885ef12eda22afe5545d4181e3b189923b54b76f`,
  `run.py` SHA-256, tutorial URL, model, BCL, pulses, and variants.
- `software`: openCARP release/build hash and binary fingerprint, bench and
  mesher fingerprints, carputils commit/module/Python, settings fingerprint,
  and the command-capture helper fingerprint.
- `inputs`: typed values with units (BCL ms, tissue dt µs, tend/timedt/spacedt
  ms, pulse count, process count) and input fingerprints.
- `environment`: the resolved `PATH`, `CARPUTILS_SETTINGS`, and library paths
  used for every subprocess.
- `plan`: the exact per-variant stage argument lists, working directories,
  timeouts, and expected artifacts. Replay uses this saved plan.
- `variants`: runtime stage outcomes, artifact maps, `sv_init.state_sha256`,
  and handoff evidence.
- `replay.command` and `replay.prerequisites`; `replay_of` on replayed runs.

The runner writes the manifest atomically before execution and after every
stage transition. A failed stage records its exit status, timeout, or missing
artifacts; remaining stages are marked `skipped` and their commands are not
launched. Logs are preserved for both successful and failed stages.

## Tissue-only Cai output

The upstream example only writes `vm.igb`. The runner's helper imports the
pinned `run.py` under the carputils Python, captures its mesher/bench/openCARP
commands without executing them, and appends the CA-02 `gvec` options to the
**tissue** command only:

```text
-num_gvecs 1 -gvec[0].name Cai -gvec[0].ID[0] Cai -gvec[0].units uM
```

It must not be passed through `--CARP-opts`, which carputils also appends to
bench. The helper also reproduces carputils' argument normalization (stripping
the quotes around names such as `"Intracellular domain"`) so the explicit
subprocess arguments match what carputils would execute. The resulting
`vm.igb`, `Cai.igb`, `INIT.sv`, and single-cell traces are bit-identical to the
CA-02 fixtures.

## Handoff guards

For `sv_init`, the runner checks before tissue execution that:

1. `INIT.sv` exists and is nonempty.
2. Its bare model line matches `DrouhardRoberge` and it has `Vm` and `Cai`
   entries.
3. Its SHA-256 is recorded as `variants.sv_init.state_sha256`.

After tissue execution it checks that:

1. `tissue/parameters.par` contains `imp_region[0].im_sv_init = INIT.sv`.
2. The tissue log contains `read_sv(): Initialization using file: INIT.sv`.

For `default`, it checks that neither the configuration nor the log uses a
saved state. Failures produce `execution_status: "failed"` with a specific
`failure.reason` (`state_missing`, `state_model_mismatch`, `state_incomplete`,
`state_config_mismatch`, `state_not_loaded`, `unexpected_state_config`, or
`unexpected_state_load`). The runner does not parse IGB measurements; comparing
initial tissue Vm/Cai against the state and writing `result.json` is CA-04's
responsibility.

## Tests

```bash
uv run --locked python -m unittest discover -s tests -v
```

The suite includes a controllable subprocess stand-in covering success,
nonzero exit, timeout, missing output after exit zero, paths with spaces, an
earlier cell-stage failure preventing tissue execution, handoff failures,
repeat/replay isolation, status artifact checks, and CLI wiring. A real-replay
test is skipped by default; enable it with:

```bash
AUTOCARP_INTEGRATION=1 \
AUTOCARP_OPENCARP_ROOT=/Users/ldq/opencarp-v20.0/root/usr/local/lib/opencarp \
AUTOCARP_CARPUTILS_PYTHON=/Users/ldq/opencarp-v20.0/venv_carputils/bin/python \
AUTOCARP_CARPUTILS_SETTINGS=$HOME/.config/carputils/settings.yaml \
uv run --locked python -m unittest discover -s tests -p 'test_integration*.py' -v
```

That test builds a plan, runs both variants, replays into a new run directory,
and checks every artifact against the CA-02 fixture hashes.

## Real CLI demo (2026-12-09)

Environment: macOS 26.7.3 arm64, openCARP v20.0
`ffce19513ca90235192fff261160f53167921877`, carputils
`49bc2a4eabc5efc019aab174142ddf89fda18812`, example
`885ef12eda22afe5545d4181e3b189923b54b76f`.

Commands (run from this worktree):

```bash
export AUTOCARP_OPENCARP_ROOT=/Users/ldq/opencarp-v20.0/root/usr/local/lib/opencarp
export AUTOCARP_CARPUTILS_PYTHON=/Users/ldq/opencarp-v20.0/venv_carputils/bin/python
export AUTOCARP_CARPUTILS_SETTINGS=$HOME/.config/carputils/settings.yaml

uv run --locked autocarp run --json --runs-dir runs/ca-03-demo \
  --run-id ca-03-demo-003
uv run --locked autocarp status ca-03-demo-003 --runs-dir runs/ca-03-demo --json
uv run --locked autocarp replay ca-03-demo-003 --runs-dir runs/ca-03-demo \
  --run-id ca-03-demo-003-replay --json
```

Observed outcome: both runs `succeeded` (exit 0). The replay's `replay_of` is
`ca-03-demo-003`. `sv_init.state_sha256` is
`e9f60d433013580378edf5945cb0b918d8db894dca762f42d72c38c03a82850e`, and its
handoff status is `verified` with the `read_sv()` load line. Every artifact
listed above exists, and the following outputs match the CA-02 fixture hashes
in both run directories:

- `default/tissue/vm.igb`, `sv_init/tissue/vm.igb`
- `default/tissue/Cai.igb`, `sv_init/tissue/Cai.igb`
- `sv_init/INIT.sv`, `sv_init/Trace_0.dat`,
  `sv_init/tissue/DrouhardRoberge_bcl_500ms.txt`

Inspectable paths:

- Original manifest: `runs/ca-03-demo/ca-03-demo-003/manifest.json`
- Replay manifest: `runs/ca-03-demo/ca-03-demo-003-replay/manifest.json`
- Original logs: `runs/ca-03-demo/ca-03-demo-003/<variant>/stdout.log`,
  `stderr.log`, and `stages/`
- Replay logs: `runs/ca-03-demo/ca-03-demo-003-replay/<variant>/stdout.log`,
  `stderr.log`, and `stages/`

## Gaps and limits

- Only the pinned macOS arm64, `--np 1`, `DrouhardRoberge`, 500 ms / 10-pulse
  configuration is exercised and reference-verified. Other models, BCL/pulse
  counts, MPI ranks, GPU, Linux, and `prepace` are not covered.
- A `running` manifest whose process was killed with `SIGKILL` is reported as
  `stale` by `status`; it is not automatically rewritten to `interrupted`.
  Normal `KeyboardInterrupt` handling does record `interrupted`.
- Replay validates saved executable fingerprints when present and reuses the
  saved commands. It does not re-resolve the carputils settings or regenerate
  the plan, so a moved simulator/carputils installation must be restored at the
  recorded paths.
- Raw simulator logs can include openCARP's `GIT repo` build line, which may
  embed an upstream CI credential. Keep `runs/` untracked and do not copy that
  line into notes, fixtures, or manifests. The runner only stores parsed build
  fields and never stores raw `-buildinfo` output.
- CA-03 records handoff evidence but does not compare tissue measurements or
  write `result.json`; those remain CA-04 work.
