# Cell-to-tissue analysis contract (CA-04)

Run `autocarp analyze <run-dir>` after executing or replaying the comparison.
Analysis reads the unmodified CA-03 `manifest.json` and writes `result.json`.
Use `--json` for machine-readable output and `--no-write` to inspect a run
without changing its files.

## Runner inputs

| Field | Use |
| --- | --- |
| `schema_version`, `recipe_id`, `run_id` | Identify the version-1 cell-to-tissue comparison. |
| `execution_status` | Both variants and all their stages must succeed before analysis can pass. |
| `variants.<variant>.working_directory` | Resolve the tissue's `im_sv_init` path relative to the variant directory. |
| `variants.<variant>.artifacts` | Locate the parameters, logs, IGB files, and saved-state evidence using run-relative paths. |
| `variants.sv_init.state_sha256` | Compare the on-disk state to the runner's hash captured before tissue execution. |
| `variants.sv_init.stages` | Check the cell command's model, pulse count, cycle length, duration, and saved-state settings. |

The [shared contract](../build-guide.md#contract-for-ca-03-and-ca-04) lists
artifact keys. The [CA-02 reference](cell-to-tissue.md#measurements) defines
the model, frame-zero measurements, units, and tolerances. Analysis confirms
the configured state path and the simulator's load message. It compares
the voltage and calcium in the tissue outputs against the pinned reference
and checks the saved-state tissue values against `INIT.sv`. The run and replay
test compares the full original and replayed fixture bytes on the reference host.

## Results and exit codes

`result.json` records the run and recipe IDs, the source manifest's SHA-256,
execution status, scientific checks, and measured values with units and
run-relative source paths. The CLI and future MCP clients can use
`verification_status` and `verification.summary` for the verdict and explanation.

| Verification status | Meaning | CLI exit |
| --- | --- | --- |
| `passed` | Execution succeeded and all required scientific checks passed. | 0 |
| `failed` | A completed run failed a required scientific check, including a missing declared artifact. | 1 |
| `incomplete` | Execution is unfinished or unsuccessful, or analysis could not use the manifest. | 1 |

Failure to write the result returns exit 2. The old hand-built CA-04 preview
used a draft input layout. The reproducible workflow uses the runner's v1 manifest.
