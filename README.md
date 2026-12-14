# AutoCARP

[![A researcher asks a coding agent to perform a study. AutoCARP contains an MCP server and a skill suite with supporting scripts. The agent invokes MCP tools or CLI commands to run openCARP, verify outputs, and explain the results.](control_center/assets/architecture.png)](control_center/assets/architecture.png)

**AutoCARP is an installable plugin for routine multiscale cardiac simulation
from a coding agent.** The goal is for a researcher to install it in Claude
Code, OpenCode, Codex, or another supported host, get help setting up
[openCARP](https://opencarp.org/), and go from a plain-language request to a
verified, replayable result. The target spans cell and tissue workflows
through prepared whole-heart cases.

The current MVP supports one verified recipe, `cell-to-tissue`, tested on
seven agent hosts with a configured openCARP v20.0 and carputils installation.
Fresh-machine simulator setup and additional recipes are pending. See the
[product spec](docs/implementation.md) for the scope and evaluation plan.

[For agent](#for-agent) · [Use with an agent](#use-with-an-agent) · [Agent command reference](#agent-command-reference) ·
[Agent examples](examples/README.md) · [Architecture](#architecture) · [Contribute](#contribute)

## For agent

Copy this block into your coding agent to have it set up AutoCARP.

```text
Set up AutoCARP for me in this coding agent.
Repository: https://github.com/ljding94/AutoCARP

1. Reuse an existing AutoCARP checkout or clone the repository. Read its
   README.md and docs/implementation.md to establish the supported scope.
2. Identify this agent host and my operating system. Follow the matching
   guide in docs/hosts/ to install AutoCARP, register the autocarp-researcher
   skill, and configure the local stdio MCP server. Preserve my existing
   agent configuration. Use the same AutoCARP installation for MCP and CLI.
3. Check for openCARP and carputils. Validate an existing installation
   against docs/reference/cell-to-tissue.md. If prerequisites are missing,
   help me install and configure them using the documented upstream setup.
   Tell me any manual steps or concrete blockers. Record the resolved
   simulator paths and versions in the MCP server environment.
4. Confirm the agent can discover AutoCARP's tools. Call list_recipes and
   check_environment. If a new session is required to load the integration,
   tell me how to restart and resume verification. Resolve reported setup
   errors before running a simulation.
5. Once ready, run the supported cell-to-tissue comparison and verify its
   results. Give me the run ID, execution and scientific verification
   statuses, measured values with units, artifact paths, and a CLI replay
   command. Run the replay with a fresh ID and confirm the original files
   are preserved. Summarize what was installed and anything still pending.
```

## Use with an agent

Use the setup guide for your host to install AutoCARP, make the researcher
skill available, and configure the local MCP server. The simulator is
[installed separately under upstream terms](https://opencarp.org/download/license).

| Tested hosts | Clean setup |
| --- | --- |
| Codex CLI 0.175.0 and Pi 1.9.0 | [Codex and Pi](docs/hosts/codex-pi.md) |
| OpenCode 1.14.28 | [OpenCode](docs/hosts/opencode.md) |
| Claude Code 2.1.281 and Grok Build 1.0.106 | [Claude Code and Grok Build](docs/hosts/claude-grok.md) |
| Hermes Agent v1.0.2 and OpenClaw 2026.12.8 | [Hermes Agent and OpenClaw](docs/hosts/hermes-openclaw.md) |

Start a fresh agent session and send this prompt.

> Use AutoCARP to compare default tissue initialization with initialization from
> a paced cell's saved state. Check the simulation environment first. Verify
> the handoff, report the measured differences with units and source files,
> and give me a command to replay the comparison.

### Instructions for agents

- **Set up.** Use the [host guide](#use-with-an-agent) and the
  [pinned simulator setup](docs/reference/cell-to-tissue.md#pinned-environment).
  Load the [researcher skill](.agents/skills/autocarp-researcher/SKILL.md) for
  simulation requests. For repository changes, read [AGENTS.md](AGENTS.md).
- **Discover and check readiness.** Call `list_recipes` and `check_environment`
  through the [AutoCARP MCP server](docs/reference/mcp-server.md#tools). If
  `ready` is false, stop before simulation and report the specific setup
  issue and how to resolve it. For unsupported requests, state the
  available recipe and ask before substituting a model or experiment.
- **Plan and run.** Use `plan_recipe` to inspect the resolved inputs and units.
  Call `run_recipe` for the requested supported recipe. If MCP is unavailable
  and shell access is available, use the [command reference](#agent-command-reference).
- **Report and replay.** Return the run ID, execution and verification
  statuses, measured values with units and source paths, and the replay
  command. Use a fresh run ID for each replay. Use `get_run_status` and
  `get_run_result` to inspect an existing run by ID.

## Architecture

AutoCARP has three responsibilities. **Skills guide the agent, interfaces
expose actions, and the shared runtime executes and verifies experiments.**
The researcher describes the study and reviews the results.

| Responsibility | Implementation |
| --- | --- |
| Workflow guidance | The [researcher skill](.agents/skills/autocarp-researcher/SKILL.md) supplies instructions and references for selecting and executing a workflow. |
| Agent actions | The [MCP server](src/autocarp/mcp_server.py) and [CLI](src/autocarp/cli.py) expose the same workflow functions to the coding agent. |
| Execution and verification | Shared Python code [plans experiments](src/autocarp/recipes/cell_to_tissue.py), [runs and replays them](src/autocarp/runner.py), and [verifies measurements](src/autocarp/analysis.py). |

The current suite has one researcher skill. Its instructions live under
`.agents/skills/`, and the reusable scripts are packaged under `src/autocarp/`.
Host setup connects these components using the [installation guides](docs/hosts/codex-pi.md).

carputils and openCARP provide the external simulation environment.
Each [run directory](docs/reference/cell-to-tissue-runner.md#run-layout)
preserves manifests, logs, state, outputs, verified measurements, and replay
instructions for the agent to inspect and explain.

The diagram shows the current cell-to-tissue implementation. Additional
skills and scripts for broader studies, figures, and PDF reports are planned.
Solid arrows show execution and results. Dashed arrows show skill guidance.

Download the [vector PDF](control_center/assets/architecture.pdf),
[editable SVG](control_center/assets/architecture.svg), or
[600 dpi PNG](control_center/assets/architecture.png). The
[figure source](control_center/assets/architecture.py) and
[draft caption](control_center/assets/architecture-caption.md) are included.
The figure uses a 180 mm manuscript width and 7–10 pt text. Its voltage map
and trace come from a fresh run of the pinned cardiac tissue example.
The [artwork and sample data record](control_center/assets/artwork-sources.md)
documents the official openCARP logo and numerical provenance.

## Demo · Default tissue vs. a paced cell’s saved state

The verified workflow runs the pinned Drouhard–Roberge comparison on a 2D
tissue sheet. One run compares the model’s default tissue initialization
with tissue initialized from a single cell paced 10 times at a 500 ms basic
cycle length.

| Tissue initialization | Membrane voltage at 0 ms (mV) | Intracellular calcium at 0 ms (µM) |
| --- | ---: | ---: |
| Default | −86.926865 | 0.300000 |
| Paced cell’s saved state (`sv_init`) | −85.710297 | 0.172033 |

The saved state starts **1.217 mV less negative** and with **0.128 µM less
intracellular calcium**. Both fields are uniform across all 2,601 nodes at
frame zero. AutoCARP checks that the tissue parameters point to `INIT.sv`,
the simulator log confirms the load, and the tissue values agree with the
saved state. See the [pinned reference and tolerances](docs/reference/cell-to-tissue.md).

### Agent command reference

An agent with shell access can execute the following commands from the
repository root using Python 3.11 or newer and `uv`. It sets the three paths
below for the [pinned openCARP v20.0 and carputils installation](docs/reference/cell-to-tissue.md#pinned-environment).
If the simulator installation uses an environment script, the agent sources it first.
The `plan` command validates the configured simulator and resolves the recipe
before creating any run artifacts.

```bash
export AUTOCARP_OPENCARP_ROOT=/absolute/path/to/opencarp
export AUTOCARP_CARPUTILS_PYTHON=/absolute/path/to/carputils/venv/bin/python
export AUTOCARP_CARPUTILS_SETTINGS=/absolute/path/to/carputils/settings.yaml
```

```bash
uv sync --locked
uv run --locked autocarp plan

mkdir -p runs
RUNS_DIR=$(mktemp -d "$PWD/runs/cell-to-tissue-demo.XXXXXX")
uv run --locked autocarp run --runs-dir "$RUNS_DIR" --run-id comparison
uv run --locked autocarp analyze "$RUNS_DIR/comparison"

uv run --locked autocarp replay --runs-dir "$RUNS_DIR" --run-id replay -- comparison
uv run --locked autocarp analyze "$RUNS_DIR/replay"
```

Expect `execution_status: succeeded` and `verification_status: passed`, with
48 scientific checks passed in each run. Inspect `result.json` in
`$RUNS_DIR/comparison` and `$RUNS_DIR/replay` for the values, units, and source
files. `manifest.json` records the resolved inputs, simulator revisions, and
replay command. The tissue logs and `sv_init/INIT.sv` carry the handoff
evidence. See the [run directory guide](docs/reference/cell-to-tissue-runner.md#run-layout).

### Agent evaluation evidence

All seven tested hosts used local Ergo to discover the MCP tools, complete two
fresh comparisons and their agent-issued replays, and handle missing
prerequisites, incomplete results, and unsupported models. Each of the
14 agent-issued replays passed 48 scientific checks and preserved all 46
original file hashes. See the [Codex and Pi pilot](control_center/stages/ca-06/index.html)
and the [five-host evaluation](control_center/stages/ca-07/index.html).

## Project tracking

The control center is a development tool for tracking this project.

```bash
uv run --locked autocarp dashboard
```

Open the [local control center](http://127.0.0.1:8765/) and select a stage to see
its demo and verification evidence. To open the checkout snapshot without
the server, double-click [control_center/index.html](control_center/index.html)
in Finder.

## Contribute

Start with [AGENTS.md](AGENTS.md), the [contributor guide](CONTRIBUTING.md),
and the [build guide](docs/build-guide.md). Run
`uv run --locked python -m unittest discover -s tests -v`.
