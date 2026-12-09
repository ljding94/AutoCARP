# CA-04 analysis contract and result schema

CA-04 owns scientific verification. It reads the run manifest produced by CA-03,
checks the saved-state handoff and the frame-zero tissue measurements, and writes
`result.json` in the run directory. Execution completion and scientific
verification are independent: a manifest may say `execution.status =
"succeeded"` while `verification.status` is `"failed"`.

This document instantiates the shared contract in
[docs/build-guide.md](../build-guide.md#contract-for-ca-03-and-ca-04). It does
not change that contract. The concrete JSON field names below are the CA-04
implementation of the contract's minimum contents and are the interface CA-03
should confirm before emitting manifests.

## Run directory layout

```text
runs/<run-id>/
  manifest.json              # CA-03: identity, inputs, execution, replay
  result.json                # CA-04: analysis result (this document)
  default/                   # variant working directory
    parameters.par
    vm.igb
    Cai.igb                  # when Cai verification output is enabled
    replay.log               # stdout/stderr, including read_sv() when applicable
    electrics.log
  sv_init/                   # variant working directory
    parameters.par
    vm.igb
    Cai.igb
    INIT.sv                  # single-cell saved state, resolved from im_sv_init
    Trace_0.dat
    DrouhardRoberge_trace_header.txt
    DrouhardRoberge_bcl_500ms.txt
    replay.log
    electrics.log
```

All artifact paths in the manifest are relative to the run directory. A
variant's `cwd` is also relative to the run directory; openCARP resolves
`imp_region[0].im_sv_init` relative to that working directory. Paths that are
absolute or escape the run directory are rejected.

## Manifest fields consumed (v1)

| Field | Required | Meaning |
| --- | --- | --- |
| `schema_version` | yes | Integer `1`. Other versions produce an `error` result. |
| `run_id` | yes | Stable run identifier. |
| `recipe.id`, `recipe.revision` | `id` yes | Recipe identity; CA-02 pins `cell-to-tissue`. |
| `execution.status` | no | Execution outcome, reported independently. Defaults to `unknown`. |
| `variants` | yes | Object keyed by `default` and/or `sv_init`. |
| `variants.<name>.init_method` | yes | `null` for default, `"sv_init"` for saved state. |
| `variants.<name>.cwd` | no | Variant working directory, default `.`. |
| `variants.<name>.parameters` | yes | Resolved `parameters.par`. |
| `variants.<name>.vm`, `.cai` | yes | IGB outputs. |
| `variants.<name>.logs` | for `sv_init` | Logs searched for `read_sv()` / `save_sv()` evidence. |
| `variants.sv_init.state.path` | yes | Saved-state artifact path relative to the run directory. |
| `variants.sv_init.state.configured_path` | no | Expected `im_sv_init` value, default `INIT.sv`. |
| `variants.sv_init.state.sha256` | recommended | Input fingerprint. Missing fingerprints produce a warning, not a failure. |
| `variants.sv_init.state.model` | no | Expected model; CA-02 pins `DrouhardRoberge`. |
| `variants.sv_init.traces` | recommended | `trace`, `header`, and `fout` single-cell protocol evidence. If omitted, a warning is recorded; if declared and missing or inconsistent, verification fails. |
| `replay` | no | Copied into the result for the agent. |

CA-04 does not modify `manifest.json`. If CA-03 wants the manifest to reference
the analysis, the proposed optional field is:

```json
"analysis": {"result": "result.json", "schema_version": 1}
```

## result.json

Top-level fields:

| Field | Meaning |
| --- | --- |
| `schema_version`, `kind` | `1` and `autocarp.analysis.result`. |
| `run_id`, `recipe` | Copied from the manifest. |
| `manifest` | Path and SHA-256 of the exact manifest analyzed. |
| `generated_at` | UTC timestamp. |
| `execution_status` | Copied from the manifest, never inferred from verification. |
| `verification.status` | `verified`, `failed`, or `error`. |
| `verification.summary` | Agent-readable summary with measured values or the first failures. |
| `verification.counts` | Passed, failed, warning, and total check counts. |
| `references` | Pinned CA-02 reference source, model, units, tolerances, protocol. |
| `variants.<name>` | Per-variant status, measurements, and state evidence. |
| `checks` | Flat list of every check with `id`, `status`, `required`, `message`, and `evidence`. |
| `replay` | Copied from the manifest. |

Each measurement records `value`, `unit`, `unit_source`, `source`, `frame`,
`time`, `time_unit`, `nodes`, `uniform`, the reference comparison (`delta`,
`tolerance`, `within_tolerance`), and whether it matches the pinned float32
value. For `sv_init`, `state` records the path, configured path, SHA-256,
model, annotated `Vm`/`Cai`, and the `read_sv()` load-evidence line.

A check `status` is `pass`, `fail`, `warn`, or `skip`. Only a failed check with
`required: true` fails verification. `warn` records degraded evidence (for
example a missing fingerprint or omitted trace declaration) without failing the
run.

### Checks

- Manifest: schema version, run ID, recipe, variants.
- Per variant: `parameters.par` present, `imp_region[0].im` model, IGB presence,
  IGB shape/parse, frame-zero uniformity and finiteness, units, and reference
  comparison.
- `default`: no `im_sv_init`, no manifest state, and no `read_sv()` in logs.
- `sv_init`: `im_sv_init` configured and resolving to the declared state
  artifact, state present, SHA-256 match, model match, annotated `Vm`/`Cai`,
  pinned single-cell values, `read_sv()` load evidence, `save_sv()` evidence,
  trace header and protocol duration/final voltage, and tissue-versus-state
  frame-zero agreement.
- Cai units are checked both in the IGB header (`unites:uM`) and in
  `parameters.par` (`gvec[0].units = uM`).

## References and tolerances

The first recipe uses the pinned CA-02 reference transcribed in
`src/autocarp/analysis.py`:

| Quantity | Reference (tutorial) | Absolute tolerance |
| --- | ---: | ---: |
| default Vm(t=0) | -86.9269 mV | 0.001 mV |
| default Cai(t=0) | 0.3 uM | 0.0001 uM |
| sv_init Vm(t=0) | -85.7103 mV | 0.001 mV |
| sv_init Cai(t=0) | 0.172033 uM | 0.0001 uM |

`tests/test_analysis.py` asserts the embedded reference matches
`tests/fixtures/cell_to_tissue/measurements.json`, so it cannot drift silently.
The exact float32 values are recorded for same-platform evidence but are not
required for verification; the absolute tolerances are the cross-platform
check.

## CLI

```bash
uv run --locked autocarp analyze runs/<run-id>            # write result.json, human summary
uv run --locked autocarp analyze runs/<run-id> --json     # full result on stdout
uv run --locked autocarp analyze runs/<run-id> --no-write # do not write result.json
```

Exit status is 0 for `verified`, 1 for `failed` or `error`, and 2 if the result
file cannot be written. A missing or malformed manifest still produces an
actionable `error` result.

## Failure behavior exercised

`tests/test_analysis.py` covers a valid fixture run, the independent CA-02
replay artifacts, and:

- missing `INIT.sv`, missing `Cai.igb`, missing logs, missing declared traces;
- state SHA-256 mismatch, wrong state model, wrong `im_sv_init` path/name,
  default variant configured with a saved state, and `sv_init` without one;
- missing `read_sv()` load evidence and a default log that unexpectedly loads
  a state;
- malformed `INIT.sv`, duplicate state annotations, malformed trace files;
- truncated `vm.igb`/`Cai.igb`, malformed IGB headers, non-uniform frame zero;
- out-of-tolerance Vm and Cai, and Cai unit mismatches;
- missing, malformed, and unsupported-version manifests, and artifact paths
  escaping the run directory.

## Open interface questions for CA-03

1. Confirm `manifest.json` as the filename and the field names above.
2. Confirm whether CA-03 will record `execution.status` per run or per stage and
   whether the analysis should require all stages to have succeeded before it
   reports `verified` (currently it does not; verification is independent).
3. Confirm the `analysis.result` back-reference field if the manifest should
   point at `result.json`.
4. Confirm whether Cai verification output (`Cai.igb`) is always produced by the
   runner or only when requested. CA-04 treats a declared Cai artifact as
   required; if the recipe makes it optional, the manifest should say so.
