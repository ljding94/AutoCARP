# AutoCARP

[![A researcher asks a coding agent to perform a study. AutoCARP contains an MCP server and a skill suite with supporting scripts. The agent invokes MCP tools or CLI commands to run openCARP, verify outputs, and explain the results.](control_center/assets/architecture.png)](control_center/assets/architecture.png)

**Cardiac simulation workflows for your coding agent.**

AutoCARP is a local agent plugin combining workflow skills, MCP tools, and
a shared Python runtime. It helps researchers set up [openCARP](https://opencarp.org/), run experiments,
and inspect verified, replayable results. The goal spans routine cell,
tissue, and prepared whole-heart studies.

The current MVP supports one pinned **cell-to-tissue initialization**
workflow using openCARP v20.0 and carputils on the recorded macOS arm64
reference environment. Experimental study tools now cover cell pacing and
restitution, cable calibration, a 3D slab, and prepared ventricular pacing.
Their broader agent comparison is in progress. Fresh-machine simulator setup
and physiological validation of organ models remain separate work.

[For agent](#for-agent) · [Host setup](#use-with-an-agent) ·
[Demo](#demo--default-tissue-vs-a-paced-cells-saved-state) ·
[Examples](#examples) · [Evaluation](#evaluation) · [Architecture](#architecture) · [Contribute](#contribute)

## For agent

Copy this block into your coding agent to have it set up AutoCARP.

```text
Set up AutoCARP for me in this coding agent.
Repository: https://github.com/ljding94/AutoCARP

1. Reuse an existing AutoCARP checkout or clone the repository. Read its
   README.md and docs/implementation.md to establish the supported scope.
2. Identify this agent host and my operating system. Follow the matching
   guide in docs/hosts/ to install AutoCARP, register the autocarp-researcher
   and autocarp-science skills, and configure the local stdio MCP server. Preserve my existing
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

Follow the host guide to install the Python runtime, register the researcher
skill, and connect the local MCP server. Use the same AutoCARP build for the agent
and replay commands. Python 3.11 or newer and `uv` are required for the
repository walkthroughs. openCARP and carputils are configured separately
using the [pinned environment guide](docs/reference/cell-to-tissue.md#pinned-environment).

| Agent host | Setup guide |
| --- | --- |
| Codex and Pi | [Install and configure](docs/hosts/codex-pi.md) |
| OpenCode | [Install and configure](docs/hosts/opencode.md) |
| Claude Code and Grok Build | [Install and configure](docs/hosts/claude-grok.md) |
| Hermes Agent and OpenClaw | [Install and configure](docs/hosts/hermes-openclaw.md) |

After setup, start a fresh session with this request.

> Use AutoCARP to compare default tissue initialization with initialization from
> a paced cell's saved state. Check the simulation environment first. Verify
> the handoff, report the measured differences with units and source files,
> and give me a command to replay the comparison.

## Demo · Default tissue vs. a paced cell’s saved state

The demo compares default initialization of a 2D Drouhard–Roberge tissue
sheet with initialization from a single cell paced 10 times at a 500 ms
basic cycle length.

| Tissue initialization | Membrane voltage at 0 ms (mV) | Intracellular calcium at 0 ms (µM) |
| --- | ---: | ---: |
| Default | −86.926865 | 0.300000 |
| Paced cell’s saved state (`sv_init`) | −85.710297 | 0.172033 |

A passing run confirms that openCARP loaded `INIT.sv` and that initial
tissue voltage and calcium agree with the saved state. Both original and
replay must pass all 48 scientific checks. Measurements, units, tolerances,
and source artifacts are documented in the
[pinned reference](docs/reference/cell-to-tissue.md).

Each run produces a `manifest.json` with resolved inputs and replay
instructions, a `result.json` with scientific checks and measurements, and
the simulation logs and outputs. The agent reports their paths and explains
the results.

<details>
<summary>Command reference for agents with shell access</summary>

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

</details>

## Examples

Start with the [agent examples](examples/README.md) for copyable prompts,
walkthroughs, and the planned study catalog.

- [Cell-to-tissue with an agent](examples/cell-to-tissue/README.md) includes
  interactive instructions and a Pi runner that records the transcript,
  independently checks results, and executes the agent-supplied replay.
- The current demo has been evaluated across seven recorded host versions
  using local Ergo. Discovery, simulation, replay, and failure-case evidence
  are recorded in the [Codex/Pi pilot](control_center/stages/ca-06/index.html)
  and [remaining-host evaluation](control_center/stages/ca-07/index.html).

[Multiscale experimental prompts](examples/multiscale/README.md) describe the
new study tools and their limits. Source-bound reporting and managed study
composition are experimental.
The architecture figure above includes sample plots reproduced
from the current tissue simulation. See the
[product spec](docs/implementation.md) for the implementation scope.

For one explicit study or supplied Vm recording, `complete_study` (CLI: `autocarp complete`) assembles the measured facts, figures, replay and exact artifact index. Supplied recordings are analyzed without a new simulation. See the [single-request guide](docs/managed-workflows.md).

[Managed workflows](docs/managed-workflows.md) add frozen protocol plans, protected simulation originals and versioned reports. The agent can submit one detached run→analysis→replay job, poll its progress, read compact measured facts, and supply its own scientific narrative for HTML/PDF assembly. The agent chooses the protocol and interprets the results. Inspect the [cell, tissue and prepared-heart demonstrations](control_center/stages/ca-18/index.html), with actual figures, movies, independent checks and PDFs.

Experimental [agent-authored study reports](docs/study-reports.md) combine your agent's analysis with source-bound figures, measurements and replay evidence as portable HTML/PDF. The [three complete study demos](control_center/stages/ca-14/index.html) include cell, tissue and prepared-heart results generated by Pi with local Ergo.

## Evaluation

The broader [18-task comparison](control_center/stages/ca-16/index.html)
recorded **36/54 AutoCARP versus 17/54 native** complete outcomes. These frozen
provisional grades await the remaining evidence-discovery and human review;
variants and repeats are correlated. This harder cohort is separate from the
older 13-task benchmark below.

The completed [CA-18 hard-task comparison](control_center/stages/ca-18/results/index.html)
recorded **23/54 AutoCARP versus 8/54 native** under its frozen checks. Inspect all
108 attempts, saved simulations, submitted reports and [resource accounting](control_center/stages/ca-18/results/resources.json).
A separate extra-metadata sensitivity audit gives 36/54 versus 15/54; it does not
replace primary scores or count as a plugin gain. The two task cohorts differ.

[CA-19](control_center/stages/ca-19/index.html) adds exact evidence export and
provided-recording analysis. Iteration now starts with a [four-attempt gate](evaluation/multimodel/README.md):
two fixed tasks on **Ergo and Gemma 4 31B**, revised plugin only. The broader
campaign was stopped after 19 completed records; every result is preserved.
Only after small adoption/science and breadth checks pass will a frozen candidate
enter the native/earlier/revised comparison. Results include tokens, cache, tool
calls, time and failed-attempt resources. Final experiments will cover all
available local coding models. **80% remains a target.** Manager-run functionality
demos are separate from unaided agent outcomes.

For development, use the [bounded evaluation check](evaluation/ca09/README.md#default-bounded-development-check).
The [Spark execution setup](evaluation/remote/README.md) runs Pi, AutoCARP and
openCARP remotely, with durable logs and results that survive an SSH disconnect.
See the [remote demonstration](control_center/stages/ca-11/index.html) for actual
results, including failed cases.

The completed [Pi + local Ergo benchmark](control_center/stages/ca-12/index.html)
covers 13 tasks across cell, tissue, prepared-organ and state-transfer workflows,
with three paired repetitions. AutoCARP completed **34/39 tasks**, versus **28/39**
for native Pi; median elapsed times were **65.0 s versus 72.3 s**.

Click any run in the comparison page to open **side-by-side recorded results**: animation or trace playback, measurement checks and original evidence. Try the [heart success/failure comparison](control_center/stages/ca-12/index.html#run=pi/organ-execute/trial-2/autocarp&compare=pi/organ-execute/trial-3/autocarp), [cell reporting failure](control_center/stages/ca-12/index.html#run=pi/cell-execute/trial-2/autocarp&compare=pi/cell-execute/trial-1/autocarp), or [3D tissue pair](control_center/stages/ca-12/index.html#run=pi/tissue-slab/trial-3/autocarp&compare=pi/tissue-slab/trial-3/native). All 81 attempts and controls have a visual or diagnostic view; missing output is labeled. [Visualization methods](evaluation/visuals/README.md).

The gains were concentrated in cell analysis and replay. Tissue and state-transfer
results tied, and native Pi completed one more prepared-organ task. Only one of
three scope/error controls met the full contract: two gave the correct blocked
answer but bypassed the requested AutoCARP check. These are descriptive results
from one host/model and a prepared environment.

Read the [report.pdf](control_center/stages/ca-12/report.pdf),
[all attempt checks](control_center/stages/ca-12/benchmark.html), and
[evaluation protocol](evaluation/ca09/README.md). Every failed attempt remains
visible. The older interrupted Mac cohorts are archived separately in the
[CA-09 stage](control_center/stages/ca-09/index.html).

The [paired Pi evaluation](evaluation/ca08/README.md) compares local Ergo
with and without AutoCARP using the same tutorial, task, simulator, and time
budget. It checks raw voltage/calcium files, state loading, separate replay,
original preservation, and agent-authored analysis and figures. Every attempt
is retained, including failures.

Open the [results and animated simulation](control_center/stages/ca-08/index.html)
or download the [evaluation report.pdf](control_center/stages/ca-08/report.pdf).
The agents write their own study artifacts. The evaluator produces the
comparison, independent simulation plots, and final PDF. This evaluation
covers one pinned recipe with a pre-provisioned simulator.

In the first three pairs, both arms completed 2/3 tasks and produced correct
simulation/replay outputs in all attempts. Review found a mislabelled time
axis and an unrequested model substitution in AutoCARP sessions. These
[reporting and scope-control gaps](control_center/stages/ca-09/index.html)
need refinement before broader workflow claims.

## Architecture

AutoCARP assigns three responsibilities.

- **Skills guide the workflow.** Instructions and references help the agent
  select a supported recipe, check readiness, and interpret results.
  [Researcher skill](.agents/skills/autocarp-researcher/SKILL.md)
- **Interfaces expose actions.** MCP tools and the CLI let the coding agent
  invoke shared workflow functions.
  [MCP contract](docs/reference/mcp-server.md)
- **The runtime executes and verifies.** Python code resolves inputs, runs
  simulation stages, preserves provenance, analyzes outputs, and supports replay.
  [Implementation plan](docs/implementation.md#agent-led-architecture)

The suite contains the cell-to-tissue researcher skill and an experimental
scientific workflow skill for additional studies and output analysis. The shared Python runtime
lives in `src/autocarp/`. Run artifacts are described in the
[run directory guide](docs/reference/cell-to-tissue-runner.md#run-layout).

The architecture figure is available as a
[PDF](control_center/assets/architecture.pdf) and
[editable SVG](control_center/assets/architecture.svg), with its
[source and caption](control_center/assets/architecture-caption.md) and
[artwork/data provenance](control_center/assets/artwork-sources.md).

## Contribute

Start with [AGENTS.md](AGENTS.md), [CONTRIBUTING.md](CONTRIBUTING.md), and the
[build guide](docs/build-guide.md). Run the required checks from the repository root.

```bash
uv run --locked python -m unittest discover -s tests -v
```

The [project control center](control_center/index.html) tracks development
milestones and review evidence. The `autocarp dashboard` command serves it locally.

openCARP is distributed under its [upstream terms](https://opencarp.org/download/license).
