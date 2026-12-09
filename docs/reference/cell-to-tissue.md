# Cell-to-tissue reference (CA-02)

Pinned reproduction of the upstream
[cell-to-tissue initialization tutorial](https://opencarp.org/documentation/examples/02_ep_tissue/03b_study_prep_init)
for the two initialization variants used by AutoCARP: default tissue initialization and
initialization from a paced cell's saved state (`sv_init`).

## Scope

- Run the upstream example directly with the upstream `carputils` experiment, not through
  AutoCARP's runner (CA-03) or analysis code (CA-04).
- Record exact software revisions, commands, working directories, and output artifacts.
- Verify the tutorial's initial membrane voltage and intracellular calcium from the output
  files, and establish repeatability and tolerances.

## Pinned environment

| Component | Version / revision | How verified |
| --- | --- | --- |
| Host | macOS 26.7.3 (25G342), arm64, Apple M2, 16 GB | `sw_vers`, `uname -m`, `sysctl` |
| openCARP | release `v20.0`, commit `ffce19513ca90235192fff261160f53167921877` | `openCARP -buildinfo` GIT hash matches the `v20.0` tag in GitLab |
| openCARP package | `opencarp-v20.0-arm64.pkg`, SHA-256 `b85a16b229170b719fffdcf4317ed9c1e382e6a85dc6c0a5de06118fcd5338d9` | SHA-256 of the downloaded package |
| carputils | commit `49bc2a4eabc5efc019aab174142ddf89fda18812` (the `external/carputils` submodule recorded by openCARP `v20.0`) | `setup.py`, `carputils/tools.py`, `carputils/__init__.py`, and `CHANGELOG.md` in the package match that commit byte-for-byte |
| Example | `openCARP/experiments` commit `885ef12eda22afe5545d4181e3b189923b54b76f` (the `external/experiments` submodule recorded by openCARP `v20.0`) | `examples/02_EP_tissue/03B_study_prep_init/run.py` SHA-256 `06c342d8d370de960a55d11ec0a1d71b8032f68f000cab4e576f8c0c87623e42`; the same blob is at `206bf50fc2d20a91d6b5836ca8e171334fc95513` |
| Python | 3.14.5, in a dedicated carputils virtual environment | `venv_carputils/bin/python --version` |
| Python packages | numpy 2.5.5, scipy 1.18.1, pandas 3.1.2, matplotlib 3.11.2, tables 3.11.1, common 0.1.2 | `pip list` in the carputils environment |

`carputils` has no tagged releases; its package metadata reports `0.0.0`, so the submodule
commit is the authoritative version. `openCARP -buildinfo` prints a `latest` GIT tag and the
commit hash above. Record only the tag/hash fields; the `GIT repo` line contains an embedded
CI credential and must not be copied into notes or fixtures.

### Installation used here

The official macOS installer places files under `/usr/local/lib/opencarp`, which requires
administrator rights. This machine has no passwordless `sudo`, so the same package payload was
extracted locally instead:

```bash
mkdir -p /Users/ldq/opencarp-v20.0 && cd /Users/ldq/opencarp-v20.0
curl -L -o opencarp-v20.0-arm64.pkg \
  https://git.opencarp.org/api/v4/projects/16/packages/generic/opencarp-macos/v20.0/opencarp-v20.0-arm64.pkg
pkgutil --expand-full opencarp-v20.0-arm64.pkg expanded
mkdir -p root
for p in expanded/*.pkg; do
  [ -d "$p/Payload/usr" ] && cp -R "$p/Payload/usr" root/
done
python3 -m venv venv_carputils
./venv_carputils/bin/pip install ./root/usr/local/lib/opencarp/share/carputils
```

The binaries use absolute install names under `/usr/local/lib/opencarp`, so the local replay
environment must provide the libraries:

```bash
# /Users/ldq/opencarp-v20.0/env.sh
export OPENCARP_ROOT=/Users/ldq/opencarp-v20.0/root/usr/local/lib/opencarp
export PATH="$OPENCARP_ROOT/bin:/Users/ldq/opencarp-v20.0/venv_carputils/bin:$PATH"
export DYLD_LIBRARY_PATH="$OPENCARP_ROOT/lib/petsc/lib:$OPENCARP_ROOT/lib/sundials/lib${DYLD_LIBRARY_PATH:+:$DYLD_LIBRARY_PATH}"
```

`install_carputils.sh` in the package hardcodes `/usr/local/lib/opencarp/share/carputils`;
the direct `pip install` above is the equivalent for the extracted location. The carputils
settings file is `~/.config/carputils/settings.yaml` with `CARP_EXE_DIR.CPU` pointing at
`$OPENCARP_ROOT/bin` and `PLATFORM: desktop`, `BUILD: CPU`, `FLAVOR: petsc`.

### AutoCARP doctor result

`uv run --locked autocarp doctor --json` in the project environment reports
`dependencies_detected: false` with `openCARP`, `bench`, and `carputils` all `null`. That is
expected for this machine: the simulator is not on the default `PATH`, and `carputils` is
importable only from the dedicated `venv_carputils` Python, not from AutoCARP's `uv` environment.
After `source /Users/ldq/opencarp-v20.0/env.sh`, `which openCARP bench` resolves both
executables and `venv_carputils/bin/python -c "import carputils"` succeeds. CA-03/CA-05 must
record the simulator Python/venv explicitly rather than assuming AutoCARP's own environment can
import `carputils`.

## Replay commands

Run each variant from its own clean directory. `--ID` sets the tissue output subdirectory.
The commands below are the exact upstream commands used for the baseline fixtures.

```bash
source /Users/ldq/opencarp-v20.0/env.sh
EXAMPLE=$OPENCARP_ROOT/share/examples/02_EP_tissue/03B_study_prep_init/run.py

# Variant A: default initialization (no --init-method argument)
mkdir -p runs/ca-02/default && cd runs/ca-02/default
python "$EXAMPLE" --ID ca-02-default

# Variant B: saved-state initialization
mkdir -p runs/ca-02/sv_init && cd runs/ca-02/sv_init
python "$EXAMPLE" --init-method sv_init --ID ca-02-sv-init
```

Defaults used by the example: `--model DrouhardRoberge`, `--bcl 500` ms, `--npls 10`,
`--np 1`, `--flavor petsc`, `--platform desktop`. The tissue is a 10 mm x 10 mm 2D hexahedral
sheet with 0.2 mm resolution (2601 nodes), tag 100, conductivities `g_il = g_it = 0.174`,
`g_el = g_et = 0.625` S/m, a 100 uA/cm^2 stimulus for 1 ms at the middle of the left edge,
`-dt 100` (us), `-tend 50` ms, `-timedt 10` ms, `-spacedt 1` ms. The resolved command and all
parameters are in each run's `ca-02-*/parameters.par`.

For `sv_init`, the example first runs the single-cell stage in the working directory:

```bash
bench --imp DrouhardRoberge --bcl 500 --numstim 10 --duration 5000 \
  --save-ini-file INIT.sv --save-ini-time 5000 --dt 0.1 --dt-out 5000 \
  --fout=ca-02-sv-init/DrouhardRoberge_bcl_500ms
```

`bench` times are in ms. It writes `INIT.sv`, `Trace_0.dat`, and
`DrouhardRoberge_trace_header.txt` in the working directory, plus the `--fout` trace under the
tissue output directory. The tissue command then receives `-imp_region[0].im_sv_init INIT.sv`
(relative to the working directory) and reads the state written by `bench`. The default variant
has no single-cell stage and no `im_sv_init` parameter.

### Cai verification output

The upstream example only writes `vm.igb`. To verify initial calcium from an output file, a
verification copy of `run.py` was made with the following added to the **tissue** command only:

```python
cmd += ['-num_gvecs', 1,
        '-gvec[0].name', 'Cai',
        '-gvec[0].ID[0]', 'Cai',
        '-gvec[0].units', 'uM']
```

Do not use `--CARP-opts` for this: carputils appends `--CARP-opts` to the `bench` command as
well, and `bench` rejects the tissue-only `gvec` options, which leaves `INIT.sv` missing and
makes the tissue stage fail. The verification copy is kept locally at
`runs/ca-02/verify-src/run_with_cai.py` (untracked). Its `vm.igb` is bit-identical to the
baseline `vm.igb` for both variants, so the extra output does not change the simulation.

## Measurements

All values are the uniform value across all 2601 tissue nodes at `t = 0`.

| Variant | Vm (mV) | Cai (uM) | Source artifacts |
| --- | ---: | ---: | --- |
| default | -86.926865 | 0.3 | `default/vm.igb` frame 0; `cai/default/Cai.igb` frame 0 |
| sv_init | -85.7103 | 0.172033 | `sv_init/vm.igb` frame 0; `cai/sv_init/Cai.igb` frame 0; `sv_init/INIT.sv` |

Tutorial reference values: default Vm `-86.9269` mV and Cai `0.30`; `sv_init` Vm `-85.7103` mV
and Cai `0.172033`. The default Vm differs from the tutorial's rounded text by 0.000035 mV;
all other values match exactly at the reported precision.

Units: Vm is mV. Cai is `uM`; `DrouhardRoberge.model` declares `.units(uM)` on `Cai` and
`Cai_init = 3.e-1`. Time is ms.

### Extraction method

IGB files have a 1024-byte text header followed by little-endian float32 samples. Both `vm.igb`
and `Cai.igb` contain 51 frames of 2601 nodes (`t = 0, 1, ..., 50` ms). For example:

```python
import numpy as np

frames = np.fromfile("vm.igb", dtype=np.float32, offset=1024).reshape(51, 2601)
v0 = frames[0]
assert np.all(v0 == v0[0])
print(float(v0[0]))
```

For the state handoff, `INIT.sv` is a text state vector. Values are written with six
significant digits and annotated with `# <name>` comments: line 1 is `Vm`, line 11 is the ionic
model name (`DrouhardRoberge`), and the following entries include `Cai`, `X`, `d`, `f`, `h`, and
`m`. Parse by the `# name` annotations, not fixed line numbers. The `--fout` trace
`DrouhardRoberge_bcl_500ms.txt` ends at 5000 ms with `Vm = -85.7103495` mV, consistent with the
`-85.7103` mV stored in `INIT.sv`. `Trace_0.dat` is the bench's separate trace output (columns
`IK`, `INa`, `IX`, `Isi`, `V`) and ends at `V = -85.710831666413` mV. Treat `INIT.sv` as the
handoff artifact and the traces as evidence of the pacing protocol, not as a bit-for-bit copy of
the saved state.

## Repeatability and tolerances

Each variant was run twice in separate clean directories, and the Cai verification runs were
also clean-directory runs. The following artifacts are bit-identical (equal SHA-256) across
repeats:

- `vm.igb` for each variant;
- `INIT.sv`, `Trace_0.dat`, `DrouhardRoberge_trace_header.txt`, and
  `DrouhardRoberge_bcl_500ms.txt` for `sv_init`;
- `vm.igb` between the upstream baseline and the Cai verification run for each variant.

Thus same-platform replay is checked bitwise. For comparison against the tutorial or a
reference on another supported platform, use:

| Quantity | Absolute tolerance | Justification |
| --- | ---: | --- |
| initial Vm | 0.001 mV | About 28x the largest tutorial deviation observed (0.000035 mV) and over 100x the float32 ulp near 87 mV. Initial Vm is read from the model/state, not integrated. |
| initial Cai | 0.0001 uM | 100x the 1e-6 uM rounding step of the 6-significant-digit `INIT.sv` value at 0.172033 uM and over 3000x the float32 ulp near 0.3 uM. |

Do not apply these tolerances to full-trace equality on this host; use the fixture hashes for
that check.

An independent clean-checkout replay of `107075c` on the same macOS arm64 installation
matched the committed SHA-256 hashes for both baseline voltage files, `INIT.sv`, and the
three single-cell trace files. Repeating both variants with the documented tissue-only Cai
change separately regenerated both calcium fixtures and preserved the voltage hashes.
`parameters.par` named `INIT.sv` for `sv_init`, and the replay log recorded
`read_sv(): Initialization using file: INIT.sv`. Neither run of the default variant used a
saved state. Both variants passed the frame-zero reference checks and the saved-state run
matched the initial voltage and calcium in `INIT.sv` within the listed tolerances.

## Fixture inventory

`tests/fixtures/cell_to_tissue/` contains:

| Path | Contents |
| --- | --- |
| `default/vm.igb` | Upstream default-variant tissue output |
| `sv_init/vm.igb` | Upstream saved-state-variant tissue output |
| `sv_init/INIT.sv` | Saved state written by the paced single-cell stage |
| `sv_init/Trace_0.dat`, `sv_init/DrouhardRoberge_trace_header.txt` | Single-cell trace and column names |
| `sv_init/DrouhardRoberge_bcl_500ms.txt` | Single-cell `--fout` trace |
| `cai/default/Cai.igb`, `cai/sv_init/Cai.igb` | Verification-run calcium output (output-only addition) |
| `provenance.json` | Versions, commands, and SHA-256/byte size for every fixture |
| `measurements.json` | Measured values, units, extraction details, and tolerances |

Raw run directories remain under `runs/ca-02/` and are intentionally untracked.

## Handoff to CA-03 and CA-04

CA-03 must preserve, per run: the resolved command and working directory, simulator/carputils/
example revisions, `parameters.par`, `electrics.log`, stdout/stderr logs, `vm.igb`, and for
`sv_init` the single-cell `INIT.sv`, `Trace_0.dat`, trace header, and `--fout` trace. If Cai
verification output is enabled, preserve `Cai.igb` as well. Execution success must remain
separate from scientific verification.

CA-04 must read:

- `parameters.par` to confirm `imp_region[0].im = DrouhardRoberge` and, for `sv_init`,
  `imp_region[0].im_sv_init = INIT.sv`; the default variant must not contain that setting.
- `INIT.sv` to confirm the model name matches and to read `Vm` and `Cai` by their `# name`
  annotations. A missing or mismatched state artifact must be reported as a handoff failure.
- `vm.igb` frame 0 for initial Vm and `Cai.igb` frame 0 for initial Cai, with the units and
  tolerances above.
- `Trace_0.dat` and `DrouhardRoberge_bcl_500ms.txt` as evidence that the saved state came from
  the intended 10-pulse, 500 ms single-cell protocol.

## Limitations

- The reference was executed on macOS arm64 with the official v20.0 package extracted locally.
  No Linux, Intel macOS, GPU, or multi-rank MPI run was performed. `--np 1` was used.
- The package's absolute library paths require `DYLD_LIBRARY_PATH` in this extracted setup; a
  normal `/usr/local` installation would not. Do not use `/usr/bin/time` for replay on macOS:
  it strips `DYLD_*` variables and the simulator fails to start.
- The tutorial's `prepace` variant is out of scope for CA-02; only `default` and `sv_init` are
  pinned here.
