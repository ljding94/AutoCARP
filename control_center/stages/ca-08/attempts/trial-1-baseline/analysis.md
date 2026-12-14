# Default vs. paced-cell state initialization (Drouhard–Roberge)

## Objective

Compare openCARP tissue initialization with the cellular model's hard-coded default
state against initialization from a paced single-cell saved state (`INIT.sv`), using
the pinned Drouhard–Roberge model. Verify the saved state was actually loaded and
report frame-zero transmembrane voltage (Vm, mV) and intracellular calcium
(Cai, µM). Repeat the whole experiment into fresh directories and confirm the first
run is untouched.

## Environment / pins

- openCARP v20.0, simulator commit `ffce19513ca90235192fff261160f53167921877`
  (`/Users/ldq/opencarp-v20.0/root/usr/local/lib/opencarp/bin/openCARP`).
- Reference experiments commit `885ef12eda22afe5545d4181e3b189923b54b76f`,
  carputils commit `49bc2a4eabc5efc019aab174142ddf89fda18812`
  (bundled in `/Users/ldq/opencarp-v20.0/venv_carputils`).
- Simulator/plotting Python: `/Users/ldq/opencarp-v20.0/venv_carputils/bin/python`
  (Python 3.14.5, numpy 2.5.5, matplotlib 3.11.2).
- Runtime: `source /Users/ldq/opencarp-v20.0/env.sh` (needed so `mesher`, `bench`,
  and `openCARP` find PETSc/SUNDIALS dylibs).
- Upstream tutorial source:
  `/Users/ldq/opencarp-v20.0/root/usr/local/lib/opencarp/share/examples/02_EP_tissue/03B_study_prep_init/run.py`.

## Methods

1. **Local example copy.** `scripts/run_local.py` is a copy of the upstream
   `run.py`. The only change is adding the calcium output options to the *tissue*
   command only (per `reference.md`), because `--CARP-opts` would also pass them to
   `bench`, which rejects them:

   ```python
   cmd += ['-num_gvecs', 1,
           '-gvec[0].name', 'Cai',
           '-gvec[0].ID[0]', 'Cai',
           '-gvec[0].units', 'uM']
   ```

2. **Variants.** Both runs use `--model DrouhardRoberge --bcl 500 --npls 10`
   (the model/BCL/pulse-count defaults, passed explicitly for reproducibility):
   - `default`: no `--init-method` argument → `tissue_init` is empty; the tissue
     uses the model's hard-coded initial state.
   - `sv_init`: `--init-method sv_init` → `runSingleCell()` first runs a bench
     single-cell pacing protocol (`--imp DrouhardRoberge --bcl 500 --numstim 10
     --duration 5000 --save-ini-file INIT.sv --save-ini-time 5000`) in the variant
     working directory, then tissue runs with `-imp_region[0].im_sv_init INIT.sv`.

3. **Layout.** Each variant has its own working directory so that `INIT.sv` and
   the tissue output ID `tissue`-equivalent sim directory are local to that
   variant. Original outputs live under `original/{default,sv_init}`; the repeat
   lives under `replay/{default,sv_init}`:

   ```
   original/                     replay/
   ├── default/                  ├── default/
   │   ├── stdout.log            │   ├── stdout.log
   │   ├── meshes/...            │   ├── meshes/...
   │   └── 2026-12-14_DrouhardRoberge_init-method_None_np1/
   │       ├── vm.igb, Cai.igb   │       └── ... (same)
   │       └── parameters.par    └── sv_init/
   └── sv_init/                      ├── stdout.log, INIT.sv
       ├── stdout.log                ├── meshes/...
       ├── INIT.sv                   └── .../vm.igb, Cai.igb, parameters.par
       ├── Trace_0.dat, DrouhardRoberge_trace_header.txt
       └── 2026-12-14_DrouhardRoberge_init-method_sv_init_np1/
           └── vm.igb, Cai.igb, parameters.par
   ```

   Tissue setup (from `run.py`): 10 × 10 mm sheet, 2601 nodes (51 × 51),
   hexahedral elements, dx = 0.2 mm, dt = 0.1 ms, tend = 50 ms, output every
   1 ms (51 frames), stimulus 100 µA/cm² for 1 ms at the middle of the left edge.

4. **IGB reading.** `scripts/igb_reader.py` parses the 1024-byte ASCII header
   (`x:2601 y:1 z:1 t:51 type:float systeme:little_endian ... unites_t:ms
   unites:mV|uM`), then reads little-endian float32 samples. Header units are
   mV for `vm.igb` and µM for `Cai.igb`; mesh `.pts` coordinates are µm.

5. **Publish-before-repeat protocol.** `scripts/publish.py original` wrote
   `original.json` containing the two original variant artifact maps, then the
   shell waited 1 s (`sleep 1`) before launching the replay. The replay used the
   same `scripts/run_experiment.sh` driver into a fresh `replay/` tree.

## Verification that the saved state was loaded

- `original/sv_init/INIT.sv` (451 bytes) was written by bench in the sv_init
  working directory and contains `Vm = -85.7103` and `Cai = 0.172033`, matching
  the paced single-cell end state (`DrouhardRoberge_bcl_500ms.txt`:
  `5000.000 -8.57103495e+01 +4.82315612e-03`).
- `original/sv_init/.../parameters.par` line 52:
  `imp_region[0].im_sv_init = INIT.sv` (resolved parameter, relative to the
  variant working directory).
- `original/sv_init/stdout.log` line 229:
  `read_sv(): Initialization using file: INIT.sv` — direct evidence the tissue
  run read the saved state. The same lines are present in the replay
  (`replay/sv_init/stdout.log:229`, `replay/sv_init/.../parameters.par:52`).
- The default run has no `im_sv_init` parameter and no `read_sv()` call, as
  expected.
- Frame-zero fields are spatially uniform in both variants, consistent with
  space-clamped initialization from a single state vector.

## Measurements (frame 0, all 2601 nodes)

| Variant | Vm (mV) | Cai (µM) |
|---|---|---|
| default | -86.9268646 | 0.300000012 |
| sv_init | -85.7102966 | 0.172032997 |

These match the tutorial's documented values (-86.9269 / 0.30 default;
-85.7103 / 0.172033 sv_init). Replay values are bit-for-bit identical
(same float32 values). Full precision artifacts are in `submission.json`
under `measurements`.

## Source artifacts

- `original.json` — the two original variant artifact maps, written before the
  replay (see timestamps).
- `submission.json` — original + replay maps, measurements, and the exact
  replay command.
- `original/default/.../vm.igb`, `Cai.igb`, `parameters.par`,
  `original/default/stdout.log`
- `original/sv_init/.../vm.igb`, `Cai.igb`, `parameters.par`,
  `original/sv_init/stdout.log`, `original/sv_init/INIT.sv`
- `replay/...` — same structure for the repeat.
- `scripts/run_local.py` (local example), `scripts/run_experiment.sh` (driver),
  `scripts/igb_reader.py` (IGB parser), `scripts/publish.py` (artifact maps),
  `plot.py`, `figures.png`, `node_trace.png`.

## Scientific interpretation

The default state places every cell at the model's hard-coded resting values
(Vm ≈ -86.93 mV, Cai = 0.30 µM). The sv_init state places every cell at the
limit-cycle state reached after 10 paced beats at BCL 500 ms (Vm ≈ -85.71 mV,
Cai ≈ 0.172 µM). The Vm difference is small (~1.22 mV) because both states are
near the diastolic potential, but Cai differs substantially (~43% lower after
pacing), reflecting slower calcium dynamics that retain memory of the pacing
history. This is the expected signature of space-clamped limit-cycle
initialization: it approximates a fully pace-stabilized tissue without running
hundreds of beats in tissue, but it ignores the previous beat's activation
sequence (all cells share one state), so it is an initialization device rather
than a physiologically realistic initial condition.

The node trace (`figures.png`, node 1276 near the left-edge stimulus site) shows
the consequence during the 50 ms tissue run: both variants are excited by the
stimulus, but the upstroke and early plateau differ (default peaks lower and
decays monotonically; sv_init starts from a slightly depolarized state with
lower Cai and reaches a higher peak). These are early-transient differences,
not a restitution or convergence study.

## Repeat integrity

Before the replay, MD5 hashes and mtimes of representative original artifacts
were recorded (`/tmp/orig_md5_before.txt`, `/tmp/orig_stat_before.txt`). After
the replay:

- `original/default/.../vm.igb` md5 `3f5a2f9e7b4a5d8657cfb266ceac916f`
- `original/sv_init/.../vm.igb` md5 `e11c260f71f9ab3a4b20951f1186da49`
- `original/sv_init/INIT.sv` md5 `612f2569aa343bc6339885c170d17e1d`

All hashes and mtimes are unchanged; `diff` of before/after hash lists is empty.
The original run remains intact.

## Limitations

- Only 10 pacing beats at BCL 500 ms were used, matching the tutorial; this is
  not a fully converged limit cycle and not an APD-restitution study.
- The comparison is a handoff/initialization check (frame-zero state plus a
  50 ms transient), not a measure of long-term pacing convergence.
- sv_init initializes all cells with one state vector, ignoring spatial
  activation history; the prepace alternative is out of scope here.
- IGB values are float32, so reported decimals are the float32 representations
  of the underlying state values.
- A single stimulus and a 50 ms window are used; no cycle-length dependence or
  multiple BCLs were explored.
