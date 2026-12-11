# Build guide

Use this guide to assign one AutoCARP work item to a fresh Codex session. The [product spec](implementation.md) defines the workflow and host targets. The [roadmap](../control_center/roadmap.json) is the source of truth for current dependencies and status.

## Assign work

| Order | Work item | Work area |
| --- | --- | --- |
| 1 | [CA-02 · Reference experiment](#ca-02--pin-the-reference-experiment) | Upstream setup and reproducible measurements |
| 2, in parallel | [CA-03 · Runner](#ca-03--run-the-first-recipe) and [CA-04 · Analysis](#ca-04--verify-and-explain-results) | Agree on the artifact contract, then split execution and scientific verification |
| 3 | [CA-05 · Skill and MCP](#ca-05--expose-the-workflow-to-agents) | Shared tools and researcher-facing skill |
| 4 | [CA-06 · Codex and Pi](#ca-06--pilot-in-codex-and-pi) | Clean installations and agent evaluations |
| 5 | [CA-07 · Remaining hosts](#ca-07--verify-the-remaining-agent-hosts) | Host setup and evidence, with one owner per host or bundle |

Open a session on the AutoCARP checkout or a worktree based on a commit containing this guide. Give it one work item and the matching section below. Use [CONTRIBUTING.md](../CONTRIBUTING.md) for worktree and status conventions. After CA-02, share the same reference revision and agree on the manifest fields before splitting CA-03 and CA-04. Put any shared contract change in its own commit so both branches can build against it.

A starter prompt for the first session:

> Work on AutoCARP CA-02 only. Read AGENTS.md, CONTRIBUTING.md, and the CA-02 section of docs/build-guide.md. Check for the pinned upstream tools, reproduce both tutorial variants, and record the commands, versions, measurements, and replay evidence. Use a separate branch or worktree. If an environment prerequisite blocks the real run, record the concrete blocker and the evidence you have. Update CA-02 in the roadmap and give me the branch, changed files, checks run, and remaining work.

## CA-02 · Pin the reference experiment

**Own** the reference notes and small fixtures. Suggested homes are `docs/reference/cell-to-tissue.md` and `tests/fixtures/cell_to_tissue/`. Write simulator outputs under `runs/`.

1. Run `uv run --locked autocarp doctor --json`. Resolve which Python environment imports carputils and verify the identity of the executables. Use the [official installation guide](https://opencarp.org/download/installation) for any missing prerequisite.
2. Choose one supported openCARP release. Record the actual simulator build, carputils version or revision, and precise upstream example revision. Capture the command arguments, working directory, and relevant runtime settings so someone else can recreate the environment.
3. Run the [official cell-to-tissue tutorial](https://opencarp.org/documentation/examples/02_ep_tissue/03b_study_prep_init) directly with carputils for default and saved-state initialization. Record exactly how the saved state was produced, the cell model, and where the tissue configuration refers to the state file.
4. Identify the inputs and output fields needed to verify the handoff and compare initial membrane voltage and intracellular calcium. Record units and where each value came from. Repeat the runs in clean directories. Document the tolerances and why they are appropriate for this reference environment.
5. Save the minimal, redistributable fixtures or document how to regenerate them. Identify which files and fields CA-03 must preserve and CA-04 must read.

**Done when** both variants replay from the documented commands, the measurements have source artifacts, and the fixture notes make the handoff unambiguous. Update CA-02 with the evidence. If setup blocks execution, record the failed command and prerequisite and keep the reference pending.

## CA-03 · Run the first recipe

**Own** the Python recipe, run lifecycle, CLI entry points, and subprocess tests. Start with the single pinned recipe from CA-02.

1. Resolve user inputs into a plan with the recipe revision, typed parameters and units, input paths, and captured runtime versions. Expose the plan through the CLI and validate it before launching any subprocess.
2. Execute the documented stages with explicit argument lists and per-run directories. Record logs, provenance, and replay instructions as the run progresses. Expose status by run ID so a new CLI invocation can inspect the same run.
3. Confirm expected artifacts before reporting execution as complete. Preserve the failed stage, exit status, and logs when a command fails or times out.
4. Test subprocess behavior with a controllable stand-in. Cover success, nonzero exit, timeout, missing output after exit zero, paths with spaces, and an earlier stage failing before tissue execution. A requested repeat gets a fresh run ID and preserves the original artifacts.
5. Replay the CA-02 recipe through the CLI and check the generated plan and artifacts against the recorded upstream run.

**Done when** the CLI can resolve, run, inspect, and replay the reference recipe. Give the analysis session a sample manifest and run directory layout.

## Contract for CA-03 and CA-04

One `cell-to-tissue` comparison run contains `default` and `sv_init`. Its root is
`runs/<run-id>/`, with a CA-03-owned `manifest.json` and a CA-04-owned `result.json`.
Use `schema_version: 1`, `recipe_id: "cell-to-tissue"`, and the same `run_id` in both.

The manifest records the pinned example revision, simulator and carputils versions, resolved
inputs with units and fingerprints, stage outcomes and their command arguments and working
directories, plus the replay command and pinned prerequisites. CA-04 reads the manifest's
`execution_status` (`running`, `succeeded`, `failed`, or `interrupted`) and
`variants.<variant>.artifacts`, a map from the keys below to declared paths relative to the
run root. The status command reports whether each artifact exists. For example,
`variants.sv_init.artifacts.state` points to `sv_init/INIT.sv`.
Resolve `im_sv_init` from the variant working directory. Keep paths within the run root.

| Artifact key | Path under each variant directory | Required for |
| --- | --- | --- |
| `parameters` | `tissue/parameters.par` | Both |
| `electrics_log` | `tissue/electrics.log` | Both |
| `stdout` | `stdout.log` | Both |
| `stderr` | `stderr.log` | Both |
| `vm` | `tissue/vm.igb` | Both |
| `cai` | `tissue/Cai.igb` | Both |
| `state` | `INIT.sv` | `sv_init` |
| `cell_trace` | `Trace_0.dat` | `sv_init` |
| `cell_trace_header` | `DrouhardRoberge_trace_header.txt` | `sv_init` |
| `cell_fout` | `tissue/DrouhardRoberge_bcl_500ms.txt` | `sv_init` |

Each variant runs with its own directory as the working directory and `tissue` as the
simulator output ID. Enable the pinned reference's tissue-only Cai output for both variants.
Record the `state` SHA-256 as `variants.sv_init.state_sha256`. Confirm the configuration
points to that artifact, compare initial tissue measurements against the state, and use the
run log to confirm openCARP loaded it.

`result.json` records `verification_status` (`passed`, `failed`, or `incomplete`), measurements
with `value`, `unit`, and run-relative `source` path, comparison tolerances, handoff evidence,
and a summary suitable for the CLI and MCP. Only a successful execution can earn verification
`passed`. Use the [CA-02 reference](reference/cell-to-tissue.md) for the model, frame-zero
measurements, units, and tolerances. Use the runner's manifest as input to analysis and publish
the result separately so that verification can be repeated from the same run directory.

For the integration review, give CA-04 an unmodified `manifest.json` generated by CA-03. The
reviewer runs and replays the comparison through the CLI from a clean checkout, verifies both
results, and confirms the replay keeps the first run intact. Include the explicit simulator
Python and environment in replay evidence. Check that a failed cell stage prevents tissue
execution and that failed, interrupted, or partial runs cannot yield passing verification.

## CA-04 · Verify and explain results

**Own** parsing, scientific checks, and structured result output. Start from the CA-02 fixtures and the shared contract so this work can proceed alongside the runner.

1. Parse only the fields needed for the first recipe. Return each measured value with its unit and source.
2. Check that the saved-state tissue configuration points to the state artifact produced by the intended single-cell run and that the state is compatible with the expected ionic model.
3. Compare the default and saved-state measurements with their pinned references. Report verification independently from execution status. Generate a summary the agent can use to explain the observed difference.
4. Test the valid reference, a missing or wrong state artifact, malformed or truncated output, and a measurement outside its tolerance.

**Done when** both variants pass against the pinned real outputs and failure fixtures produce actionable results. After CA-03 and CA-04 merge, exercise the full CLI run and result verification before starting MCP work.

## CA-05 · Expose the workflow to agents

**Own** the local stdio MCP adapter, tool contract tests, and researcher-facing skill. Keep contributor instructions in the existing project skill.

1. Expose a small tool set for recipe discovery, environment checking, planning, starting a run, checking status, and reading results. Call the same Python operations as the CLI.
2. Agree on tool arguments and structured result fields. Keep observable outputs consistent between the CLI and MCP. Reserve stdio output for protocol messages and route diagnostics to stderr.
3. Use the measured local run duration to decide whether the first tool call can wait for completion. If a run must outlive the client session, verify that the backend retains its state independently and that a new session can retrieve it by run ID.
4. Write a shared skill that helps the agent recognize supported requests, handle setup failures, choose the right recipe, and cite measurements and replay instructions in its answer.
5. Test a real stdio connection, tool discovery, invalid input, and a run that can also be inspected through the CLI.

**Done when** a tool-started run yields the same verifiable result and replay command as a CLI-started run.

## CA-06 · Pilot in Codex and Pi

**Own** clean-install instructions and the shared evaluation cases. Use local Ergo for host tests when the host supports it. Record the actual host, model, transport, and simulator environment for each result.

Use the same prompt in fresh sessions on both hosts:

> Compare default tissue initialization with initialization from a paced cell's saved state. Verify the handoff, explain the measured difference, and give me a command to replay the comparison.

Inspect the tool trace and actual run artifacts. Check that the agent chose the pinned recipe, both variants reached the expected measurements, and the supplied replay command works from the CLI. Repeat the main case in fresh sessions. Include a missing prerequisite, incomplete output, and unsupported request. If the runner supports persistent jobs, test result retrieval from a fresh session.

**Done when** both hosts pass from clean configurations and the recorded evidence is sufficient to reproduce the evaluation.

## CA-07 · Verify the remaining agent hosts

**Own** the host wrappers or setup instructions for Claude Code, Grok Build, OpenCode, Hermes Agent, and OpenClaw. Use the [compatibility matrix](implementation.md#agent-host-compatibility) to pick the install path. After the pilot contracts settle, split the remaining hosts across sessions. Coordinate Claude Code and Grok Build if they share a bundle. Keep host files limited to installation, tool launch, and discovery.

Run CA-06's evaluation unchanged for each host. For a gateway or isolated runtime, check paths and simulator access in the actual execution environment. For each host, record discovery and successful scientific execution as separate checks.

**Done when** all five hosts pass the shared evaluation on recorded versions. Specify partial coverage per host if one of the cases is still pending.

## Close out a session

Run `uv run --locked python -m unittest discover -s tests -v` plus the checks for the assigned work item. Update the roadmap with the evidence and any blocker. Hand off the work item ID, branch or commit, changed interfaces, exact commands and outcomes, and the first remaining action. Keep raw simulator output and detailed agent traces local. Commit compact fixtures and summary evidence with their provenance.

## Show a demo at each stage

Give the user a runnable command or a prompt they can repeat, the tested commit and environment,
and the observed outcome. For a simulator run, include the run ID and paths to its manifest, logs,
measurements, and saved-state evidence where available. Use the real simulator for the success
demo and show any failure cases required by the work item. List checks still pending.

| Stage | Demo to show |
| --- | --- |
| CA-01 | CLI and control center from a fresh install, including the environment check output. |
| CA-02 | Both pinned upstream runs, with frame-zero voltage and calcium, the `INIT.sv` load line, and independent replay evidence. |
| CA-03 | A real comparison through the AutoCARP CLI and a replay into a new run directory. Show both run IDs, statuses, and artifact paths. |
| CA-04 | The validation result for both real variants, including measurements and state-load evidence. Show a failed state-handoff check too. |
| CA-05 | One comparison started through the installed skill and local MCP server, then inspected and replayed through the CLI. |
| CA-06, CA-07 | The shared plain-English evaluation on each supported host, with the host version, output evidence, and CLI replay. |
