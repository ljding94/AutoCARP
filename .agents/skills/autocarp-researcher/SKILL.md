---
name: autocarp-researcher
description: Run and verify the pinned openCARP cell-to-tissue comparison through AutoCARP's local MCP tools. Use when a user asks to compare default tissue initialization with a paced cell's saved state, run the cell-to-tissue recipe, inspect a run, or explain verified Vm/Cai measurements.
---

# AutoCARP cell-to-tissue researcher

Use this skill for the pinned `cell-to-tissue` recipe only: a 2D
DrouhardRoberge tissue sheet with `default` and `sv_init` initialization. Do not
offer it for arbitrary models, `prepace`, organ-scale simulations, or unpinned
parameter studies.

## Setup check

1. Call `list_recipes` to confirm the recipe, variants, defaults, and pinned
   reference.
2. Call `check_environment`.
   - If `ready` is false, report the `errors` and the missing environment
     variables (`AUTOCARP_OPENCARP_ROOT`, `AUTOCARP_CARPUTILS_PYTHON`,
     `AUTOCARP_CARPUTILS_SETTINGS`, and optionally `AUTOCARP_RUNS_DIR`).
   - Stop after reporting the setup failure and its fix. The requested
     comparison has no measurements in this session.
   - `checks` describes PATH/import discovery in the MCP server's own Python;
     `ready` reflects the configured simulator environment.

## Run and verify

1. Call `plan_recipe` with an optional `run_id`. Review the resolved model,
   BCL (ms), pulse count, variants, and artifact paths. Planning does not create
   a run directory.
2. Call `run_recipe` with the same `run_id`. It runs both variants and the
   Python analyzer, then returns `execution_status`, `verification_status`,
   `manifest_path`, `result_path`, measurements, and replay instructions.
3. Interpret the two statuses independently:
   - `execution_status: succeeded` means the subprocesses finished and required
     artifacts exist.
   - `verification_status: passed` means the scientific checks passed. Never
     claim scientific success from execution alone.
   - `ok` is false when setup, execution, or verification fails. Use
     `execution_status` and `verification_status` for the detailed outcome.
4. If `verification_status` is `failed` or `incomplete`, report
   `verification.summary`, `failed_checks`, and the relevant log/artifact paths.
   Do not present the run as verified.
5. Use `get_run_status` to inspect stage outcomes and artifact presence, and
   `get_run_result` to read the canonical result. `get_run_result` generates
   `result.json` if it is missing.

## Explain measurements

- Report frame-zero Vm in mV and Cai in µM for both `default` and `sv_init`,
  with the run-relative `source` paths returned by the tool.
- Mention the saved-state handoff: `sv_init/INIT.sv`, its SHA-256, the
  `imp_region[0].im_sv_init = INIT.sv` configuration, and the
  `read_sv(): Initialization using file: INIT.sv` load line.
- Use the reference tolerances returned in `references.tolerances`.
- Attribute the initial differences to loading the saved state vector in
  place of the model defaults. Frame-zero measurements alone cannot
  establish which phase of a beat was captured or whether pacing converged.
- Give one standalone `autocarp replay` invocation using the returned runs
  directory and original run ID. Include an explicit, fresh `--run-id` and
  give the matching `autocarp analyze` command using that exact directory.
  The installed CLI and MCP server must come from the same AutoCARP build.
  Tell the user to activate its venv or put its `bin` directory on `PATH`.
  Use literal paths and run IDs in the commands. Leave the original run intact.

## Response template

```text
Run <run_id>: execution <execution_status>, verification <verification_status>.
Default: Vm(t=0) = <value> mV, Cai(t=0) = <value> uM.
Saved state: Vm(t=0) = <value> mV, Cai(t=0) = <value> uM.
State handoff: sv_init/INIT.sv (sha256 <hash>) loaded by openCARP.
Sources: <run-relative vm.igb/Cai.igb paths>.
Run the replay and analysis with the AutoCARP venv bin on PATH:
autocarp replay --runs-dir '<absolute-runs-dir>' --run-id '<fresh-id>' -- '<run-id>'
autocarp analyze '<absolute-runs-dir>/<fresh-id>'
```

## Failure handling

- Unsupported request: say only the pinned cell-to-tissue comparison is
  supported by this recipe and list what is missing. Stop. Never run a
  different model or experiment without explicit user approval.
  For explicitly requested separate cell/tissue studies and output analysis,
  use the autocarp-science skill and list_studies catalog.
- Setup failure: show `check_environment.errors` and how to fix the configured
  server. End the comparison at that point. Prior runs in other directories
  cannot verify the requested run.
- Execution failure: report `failure.reason`, the failed stage, and the stage
  log paths from `get_run_status`.
- Scientific failure: report `failed_checks` and the analyzer summary. A
  successful subprocess is not scientific evidence.
- Missing or mismatched manifest: `get_run_result` returns `ok: false` and
  `verification_status: incomplete`. It does not use or overwrite an existing
  `result.json`; ask for the run to be restored or rerun rather than treating
  the cached file as evidence. Report the requested run as incomplete and
  stop. A similarly named run elsewhere cannot establish this run's result.

See [the MCP server guide](../../../docs/reference/mcp-server.md) for
installation, client configuration, and the real stdio smoke test.
