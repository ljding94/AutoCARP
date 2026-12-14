# AutoCARP

AutoCARP is an installable plugin for coding agents such as Claude Code,
OpenCode, and Codex. Its goal is to help researchers set up local
[openCARP](https://opencarp.org/) and run, verify, and replay routine
multiscale cardiac simulations. The researcher skill and local MCP server
use the same workflow core as the CLI.

The verified MVP runs one pinned cell-to-tissue recipe with an existing
openCARP and carputils installation. See the [product spec](docs/implementation.md)
for the full workflow, verified scope, and next evaluation.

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

### Run the CLI demo

From the repository root, use Python 3.11 or newer and `uv`. Set the three
paths below for your [pinned openCARP v20.0 and carputils installation](docs/reference/cell-to-tissue.md#pinned-environment).
If your simulator installation uses an environment script, source it first.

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

### Try the same demo with an agent

| Tested hosts | Clean setup |
| --- | --- |
| Codex CLI 0.175.0 and Pi 1.9.0 | [Codex and Pi](docs/hosts/codex-pi.md) |
| OpenCode 1.14.28 | [OpenCode](docs/hosts/opencode.md) |
| Claude Code 2.1.281 and Grok Build 1.0.106 | [Claude Code and Grok Build](docs/hosts/claude-grok.md) |
| Hermes Agent v1.0.2 and OpenClaw 2026.12.8 | [Hermes Agent and OpenClaw](docs/hosts/hermes-openclaw.md) |

Start a fresh session with the [researcher skill](.agents/skills/autocarp-researcher/SKILL.md)
and [AutoCARP MCP server](docs/reference/mcp-server.md), then send this prompt.

> Compare default tissue initialization with initialization from a paced cell's
> saved state. Verify the handoff, explain the measured difference, and give me
> a command to replay the comparison.

All seven tested hosts used local Ergo to discover the MCP tools, complete two
fresh comparisons and their agent-issued replays, and handle missing
prerequisites, incomplete results, and unsupported models. Each of the
14 agent-issued replays passed 48 scientific checks and preserved all 46
original file hashes. See the [Codex and Pi pilot](control_center/stages/ca-06/index.html)
and the [five-host evaluation](control_center/stages/ca-07/index.html).

## Control center

```bash
uv run --locked autocarp dashboard
```

Open the [local control center](http://127.0.0.1:8765/) and select a stage to see
its demo and verification evidence. To open the checkout snapshot without
the server, double-click [control_center/index.html](control_center/index.html)
in Finder.

## Contribute

Use the [contributor guide](CONTRIBUTING.md) and [build guide](docs/build-guide.md).
Run `uv run --locked python -m unittest discover -s tests -v`. openCARP is
installed separately under its [upstream terms](https://opencarp.org/download/license).
