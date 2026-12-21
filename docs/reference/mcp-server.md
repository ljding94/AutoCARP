# AutoCARP MCP server (CA-05)

AutoCARP exposes the pinned cell-to-tissue recipe, supported scientific studies,
provided-data analysis and report assembly through a local stdio
[Model Context Protocol](https://modelcontextprotocol.io/) server. The server is
a thin adapter: planning, execution, replay, and scientific verification all run
through the same Python functions as the CLI.

## Install and launch

From an AutoCARP checkout with Python 3.11+ and `uv`:

```bash
uv sync --locked
uv run --locked autocarp-mcp
```

`autocarp-mcp` is the console script for `autocarp.mcp_server:main`. The
equivalent module invocation is `uv run --locked python -m autocarp.mcp_server`.
The process speaks MCP on stdin/stdout. Do not write to its stdout; server
diagnostics go to stderr. Set `AUTOCARP_MCP_LOG_LEVEL=INFO` (or `DEBUG`) when
troubleshooting.

The only runtime dependency added for CA-05 is the official Python MCP SDK,
pinned to `mcp>=1.0,<2` in `pyproject.toml` and `uv.lock`.

For a clean host install, build the wheel from the locked checkout, install
it into an isolated venv with the `uv.lock` constraints, start
`<venv>/bin/autocarp-mcp` by absolute path, and put `<venv>/bin` on the host and
replay `PATH`. See the [Codex and Pi clean-install setup](../hosts/codex-pi.md)
for the exact commands and clean-profile configuration.

## Configuration

The server uses the same environment settings as the CLI. Set these in the MCP
client configuration or the launching shell:

| Variable | Purpose |
| --- | --- |
| `AUTOCARP_RUNS_DIR` | Run root, default `runs` |
| `AUTOCARP_OPENCARP_ROOT` | openCARP installation prefix |
| `AUTOCARP_CARPUTILS_PYTHON` | Python interpreter that imports carputils |
| `AUTOCARP_CARPUTILS_SETTINGS` or `CARPUTILS_SETTINGS` | carputils `settings.yaml` |
| `AUTOCARP_EXAMPLE` | Optional pinned `03B_study_prep_init/run.py` override |

The simulator Python is separate from the MCP server's Python. The server does
not need to import carputils itself; the core invokes the configured carputils
interpreter for plan capture.

### Example stdio client configuration

Use absolute paths and the checkout as `cwd`:

```json
{
  "mcpServers": {
    "autocarp": {
      "command": "uv",
      "args": ["run", "--locked", "autocarp-mcp"],
      "cwd": "/Users/ldq/Work/AutoCARP",
      "env": {
        "AUTOCARP_RUNS_DIR": "/Users/ldq/Work/AutoCARP/runs",
        "AUTOCARP_OPENCARP_ROOT": "/Users/ldq/opencarp-v20.0/root/usr/local/lib/opencarp",
        "AUTOCARP_CARPUTILS_PYTHON": "/Users/ldq/opencarp-v20.0/venv_carputils/bin/python",
        "AUTOCARP_CARPUTILS_SETTINGS": "/Users/ldq/.config/carputils/settings.yaml"
      }
    }
  }
}
```

## Tools

All tools return a JSON object with `ok`. `ok` is true when the requested goal
succeeded: the environment is ready, a plan is valid, a run executed and
verified, or a status/result read completed. It is false for setup, execution,
or verification failures. Use `execution_status` for the run lifecycle and
`verification_status` for the CA-04 result.

For scientific utilities, `ok` means the operation was accepted or completed,
not independent numerical or physiological acceptance. In particular,
`complete_study` and `complete_workflow` can return `ok: true` with `state: running`: follow the same-tool
`next_action` until completed or failed. Completed responses list actual checks
and their validation scope; finish with the requested artifacts. A request to
report a measured quantity does not request a separate PDF document.

| Tool | Purpose | Side effects |
| --- | --- | --- |
| `complete_study` | Single-study or supplied-recording task with explicit parameters. Optional typed `delivery_options` publishes named answers/plots before completion; supports bounded polling and checked reuse. | Creates measured artifacts and a read-only index; supplied-data mode never simulates |
| `complete_workflow` | Whole explicit typed plan through existing managed stages. Optional typed delivery and five-field agent-authored narrative; same-tool polling and verified cached reuse. | Creates versioned scientific artifacts and explicitly requested reports/deliveries |
| `analyze_recording` | Preferred supplied Vm/IGB analysis: workspace and recording_path only. Publishes final completion.json. Measures the true clock/field and writes the node-0 plot/index without simulation. | Derived artifacts and read-only generated index |
| `list_studies` | Supported protocols, models and parameter schemas. | None |
| `manage_workflow` | Coupled plans, individual stages, detached jobs, agent-authored narrative reports and exact exports. | Versioned workflow artifacts |
| `deliver_workflow` | Publish requested filenames from existing measured references, plots and reports using typed options. Missing requested reports return `awaiting_narrative`. | Byte-identical copies, flat answers and an integrity receipt |
| `run_study` / `replay_study` | Lower-level simulation or replay; final index assembly is separate. | Fresh run/replay outputs |
| `analyze_output` | Shared numerical parsers and source-bound plots/animations. | Requested derived artifacts |
| `create_report` / `check_report` | Assemble or preflight an explicitly requested report document with agent-written interpretation. | Assembly writes artifacts; preflight is read-only |
| `list_recipes` | Describe `cell-to-tissue`, its variants, defaults, and pinned reference. | None |
| `check_environment` | Resolve simulator paths, validate pinned versions, and report actionable setup errors. | None |
| `plan_recipe` | Resolve and validate a plan without creating a run directory. | None |
| `run_recipe` | Run both variants, write `manifest.json` and `result.json`, and return measurements and replay instructions. | Creates `runs/<run-id>/` |
| `get_run_status` | Read stage outcomes, artifact presence, and handoff evidence by run ID. | None |
| `get_run_result` | Read the canonical result, refreshing it with the Python analyzer when a manifest is present so stale evidence cannot pass. A missing manifest returns `ok: false` and `verification_status: incomplete` without using or overwriting an existing `result.json`. | Writes/refreshes `result.json` only when the manifest identity matches the requested run |

`plan_recipe` and `run_recipe` accept an optional `run_id`; one is generated when
omitted. `get_run_status` and `get_run_result` require `run_id`. Only
`recipe_id: "cell-to-tissue"` is supported. Invalid inputs produce a structured
error with `ok: false`, `error.type`, and `error.message`.

### Call shape

`complete_study`, `complete_workflow`, `analyze_recording` and `deliver_workflow` use flat arguments.
For supplied data call `analyze_recording`:

```json
{"workspace":"/absolute/study","recording_path":"inputs/vm.igb"}
```

For new simulations call `complete_study` with study_id and parameters. Do not
supply both modes. `list_recipes` and `list_studies` take `{}`. The remaining
tools use one top-level `params` object, for example:

```json
{"params": {"run_id": "ca-05-reviewer-stdio"}}
```

Follow the advertised tool schema. `check_environment` reports setup problems in
`errors` and, when not ready, an `error` object of type `EnvironmentNotReady`.

`complete_workflow` takes a typed `plan` with ordered scientific components;
`manage_workflow` accepts the same typed plan under its `params` object. Inline
report narratives contain a `summary` string and four nonempty arrays of
paragraph strings: `methods`, `results`, `limitations`, `conclusions`.
At `awaiting_narrative`, write those fields from
the returned actual facts and resume the same request with `narrative` added.
Keep the plan, requested paths and execution limits unchanged. See
[managed workflows](../managed-workflows.md#complete-an-explicit-workflow) for
the CLI equivalent, request ownership and read-only completed reuse.

### Result fields

`run_recipe` and `get_run_result` include:

- `run_id`, `execution_status`, and canonical `verification_status`
  (`passed`, `failed`, or `incomplete`).
- `manifest_path` and `result_path`.
- `verification.summary` and check counts.
- Per-variant `measurements` with `value`, `unit`, run-relative `source`, frame,
  and reference tolerance details. Vm is in mV; Cai is in µM.
- `sv_init.state` with the `INIT.sv` hash, model, and `read_sv()` load evidence.
- `replay.command` and `replay.prerequisites`. The command is the CLI replay
  string recorded in the manifest.
- `failed_checks` for actionable scientific failures.

`run_recipe` is synchronous. The measured local runtime is a few seconds, so the
first tool call can wait for completion. If a future recipe outlives the client
session, the run directory remains the source of truth and `get_run_status` /
`get_run_result` can retrieve it by run ID in a new session.

## Replay a tool-started run through the CLI

Use the `replay.command` returned by `run_recipe` or `get_run_result`, then run
the analyzer on the new run:

```bash
uv run --locked autocarp replay --runs-dir /Users/ldq/Work/AutoCARP/runs/ca-05 \
  --run-id ca-05-stdio-003-replay -- ca-05-stdio-003
uv run --locked autocarp analyze /Users/ldq/Work/AutoCARP/runs/ca-05/ca-05-stdio-003-replay
```

The replay gets a fresh run ID and leaves the original run untouched. The
analyzer writes `result.json` in the replay directory.

`replay.command` starts with `autocarp`. In a clean host install, run it with
the same isolated venv's `bin` directory on `PATH`, or replace `autocarp` with
the absolute `<venv>/bin/autocarp`. Use a fresh `--run-id` and pass that
exact directory to `autocarp analyze`.

## Real stdio smoke test

The CA-05 smoke test starts `autocarp-mcp` as a real stdio subprocess, lists
tools, calls all six operations, runs both variants, replays through the CLI,
and checks that the original run's file hashes are unchanged.

```bash
AUTOCARP_INTEGRATION=1 \
AUTOCARP_OPENCARP_ROOT=/Users/ldq/opencarp-v20.0/root/usr/local/lib/opencarp \
AUTOCARP_CARPUTILS_PYTHON=/Users/ldq/opencarp-v20.0/venv_carputils/bin/python \
AUTOCARP_CARPUTILS_SETTINGS=$HOME/.config/carputils/settings.yaml \
AUTOCARP_RUNS_DIR=/Users/ldq/Work/AutoCARP/runs/ca-05 \
AUTOCARP_MCP_EVIDENCE_DIR=/Users/ldq/Work/AutoCARP/runs/ca-05/evidence \
AUTOCARP_MCP_RUN_ID=ca-05-stdio-003 \
uv run --locked python -m unittest tests.test_mcp_stdio_integration -v
```

Evidence from the reference run:

- `runs/ca-05/evidence/commands.txt` — server and CLI replay commands.
- `runs/ca-05/evidence/stdio-server.log` — server stderr (protocol stayed on
  stdout).
- `runs/ca-05/evidence/tool-outputs.json` — structured outputs from all six
  tools plus the CLI replay.
- `runs/ca-05/ca-05-stdio-003/` — MCP-started run, `manifest.json`, and
  `result.json`.
- `runs/ca-05/ca-05-stdio-003-replay/` — CLI replay and its `result.json`.

Both runs passed 48 scientific checks with `verification_status: passed`, and
the original run's files were unchanged by the replay.

## Limits

- Only the pinned `cell-to-tissue` recipe, `DrouhardRoberge` model, default and
  `sv_init` variants, and single-rank macOS arm64 reference environment are
  covered. Other models, `prepace`, MPI ranks, GPU, and Linux are not verified.
- `run_recipe` refuses to overwrite an existing run ID. Use a new ID for a
  repeat, or `replay` for a saved-plan repeat.
- `get_run_result` writes or refreshes `result.json` from the current
  artifacts only when `manifest.json` exists and its `run_id` matches the
  requested run. A missing or mismatched manifest returns an actionable
  `incomplete` result and never uses or overwrites an orphaned `result.json`.
  Use the CLI `autocarp analyze --no-write` if a read-only inspection is
  required.
- The server is local and unauthenticated. Do not expose it as a network
  service.


## Experimental scientific workflow tools

CA-09 adds four tools alongside the original verified recipe interface.
Scientific rules are shared with `autocarp science`, `autocarp study`, and
`autocarp study-replay` in the Python core.

- `list_studies` describes five study templates and their defaults.
- `run_study` executes an explicitly selected study into a fresh directory.
- `replay_study` reuses its resolved configuration and captures original hashes.
- `analyze_output` reads IGB/bench/mesh data, measures APD90/CV/activation,
  or generates a PNG/PDF with its actual plotted CSV and source-bound sidecar.

The templates cover cell pacing, restitution, cable CV, Niederer tissue, and
bounded organ pacing. Organ pacing requires a prepared CARP mesh in explicit
um coordinates. Its isotropic DrouhardRoberge protocol is an execution demo.
Execution manifests remain verification_status=unverified until independent
reference checks establish numerical acceptance. They do not inherit the
cell-to-tissue recipe's 48-check verification claim.

The [science skill](../../.agents/skills/autocarp-science/SKILL.md) lists
operations, required options, scientific definitions, and interpretation limits.
The [CA-09 benchmark](../../evaluation/ca09/README.md) records agent comparisons.

### Checked file delivery

For a single study, `complete_study` accepts optional `delivery_options` with the
same named destination fields as `deliver_workflow`. The index `output` remains
separate from the flat `answers` destination. Follow its returned `next_action`
while running: it retains delivery options and the existing execution bounds
(`timeout_s=900`, maximum 3600; `budget_s=3600`, maximum 14400). These fields are
accepted by the MCP signature as well as the shared core. The calling agent's
own time and tool limits still apply. A missing requested report returns
`awaiting_narrative` and a `completion_action` for resuming after report creation.

`deliver_workflow` uses flat `workspace` and typed `options` fields. Options name the
requested `answers`, `plot_png`, `plot_csv`, `report_directory`, `report_spec`,
optional `measurements`, `primary_component` and `receipt`. It shares the CLI
`workflow deliver --delivery-options JSON` core action.

A missing requested report returns `awaiting_narrative` with actual facts, a blank
five-field template and the report action. The agent writes the interpretation,
runs report, then repeats delivery. `completed` means requested files exist and
are source-bound. Existing outputs are reused only if their bytes, original
sources and workflow/report bindings still match. Updated reports need fresh
delivery paths. No scientific calculations or interpretation are generated here.
