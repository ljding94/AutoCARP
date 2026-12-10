# AutoCARP

Skills, MCP, and CLI for reproducible openCARP simulations.

AutoCARP aims to give Claude Code, Codex, Grok Build, Pi, OpenCode, Hermes Agent, and OpenClaw the ability to run, verify, and explain reproducible cardiac electrophysiology experiments with [openCARP](https://opencarp.org/) and [carputils](https://opencarp.org/about/opencarp-ecosystem). One workflow core serves the CLI, MCP server, and host integrations.

The first milestone uses the [upstream cell-to-tissue tutorial](https://opencarp.org/documentation/examples/02_ep_tissue/03b_study_prep_init) to compare default and saved-state tissue initialization. Codex and Pi are the pilot hosts. See the [compatibility plan](docs/implementation.md#agent-host-compatibility) for the integration paths and verification criteria for all seven hosts.

## Run locally

With Python 3.11 or newer and `uv` available:

```sh
uv sync --locked
uv run --locked autocarp dashboard
```

Open the [control center](http://127.0.0.1:8765). It shows the current milestone, dependencies, acceptance checks, and implementation evidence for this checkout. Refresh after pulling or editing the tracker.

Expand a work item and select **Open stage page** for its demo and evidence. You can also double-click [control_center/index.html](control_center/index.html) to open this checkout's roadmap snapshot directly from Finder.

```sh
uv run --locked autocarp doctor --json
uv run --locked python -m unittest discover -s tests -v
```

`doctor` detects `openCARP` and `bench` on PATH and checks for `carputils` in the Python environment that launched it. It returns exit code 1 if a dependency is missing. The [verified reference environment](docs/reference/cell-to-tissue.md#pinned-environment) records the simulator and carputils versions used for the baseline. See the [official upstream installation instructions](https://opencarp.org/download/installation) for installation help.

## Work on the project

- [Build guide](docs/build-guide.md) for work item instructions, session handoffs, and acceptance checks.
- [Contributor guide](CONTRIBUTING.md) for taking a work item, using a worktree, and handing work off.
- [Project instructions for agents](AGENTS.md) and a [project-local skill](.agents/skills/autocarp/SKILL.md).
- [Architecture and test plan](docs/implementation.md) for the first workflow and release gates.
- [Roadmap data](control_center/roadmap.json) for the dashboard. This is the shared source of progress for the checkout.

The CLI can plan, run, inspect, replay, and analyze the [pinned cell-to-tissue workflow](docs/reference/cell-to-tissue-runner.md). Scientific verification writes a separate result for each run. OpenCARP is installed separately under its [upstream terms](https://opencarp.org/download/license).

## MCP server and researcher skill

The local stdio MCP server exposes the same pinned workflow as the CLI:

```sh
uv sync --locked
uv run --locked autocarp-mcp
```

Configure `AUTOCARP_OPENCARP_ROOT`, `AUTOCARP_CARPUTILS_PYTHON`,
`AUTOCARP_CARPUTILS_SETTINGS`, and optionally `AUTOCARP_RUNS_DIR` in the MCP
client. See the [MCP server guide](docs/reference/mcp-server.md) for client
configuration, tool schemas, and the real stdio smoke test. The
[researcher skill](.agents/skills/autocarp-researcher/SKILL.md) teaches an
agent to check the environment, run the comparison, interpret Vm/Cai with
units and sources, and replay through the CLI.
