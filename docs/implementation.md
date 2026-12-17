# Implementation and verification plan

## Product goal

AutoCARP is a local-first, installable plugin for researchers and educators who use coding agents such as Claude Code, OpenCode, and Codex. Its goal is routine multiscale cardiac simulation with openCARP, from cell and tissue workflows through prepared whole-heart cases.

1. **Install AutoCARP.** Follow the host's documented installation path so a fresh agent session can discover the workflow skills and invoke the supplied scripts through the supported host interfaces.
2. **Set up openCARP.** The agent checks the actual execution environment, helps the user install or locate a supported openCARP and carputils environment, and verifies readiness. openCARP is obtained separately under upstream terms. Setup guidance should identify the next action when a prerequisite cannot be resolved.
3. **Run a supported experiment.** The researcher describes the task in plain language. The agent selects a documented recipe, asks for missing scientific inputs, and makes the resolved model, parameters, and units visible before execution. It reports unsupported requests and seeks confirmation before substituting a model or experiment.
4. **Inspect and reproduce the result.** The agent reports execution status and scientific verification separately, with measured values, units, artifact paths, a run manifest, and replay instructions. The agent executes replay through the supplied tools or scripts and reports its outcome.

## Agent-led architecture

AutoCARP consists of an MCP server and a skill suite with supporting workflow
scripts, integrated into an existing coding agent. The researcher supplies the scientific request,
resolves questions about the study, and reviews the artifacts. The agent
handles setup, planning, execution, analysis, verification, and replay.

The MCP server exposes structured tools that call shared Python functions.
The skill suite contains workflow guidance and supporting scripts.
Skills describe how to select and compose supported workflows. Scripts
perform repeatable operations and preserve evidence. The suite has a
researcher skill for the verified cell-to-tissue recipe and an experimental
scientific-study skill for cell pacing/restitution, conduction-velocity
calibration, a 3D slab, and prepared isotropic ventricular pacing. Shared
modules handle execution, binary/mesh measurements, source-bound plotting,
and replay. The Python modules share
their scientific and execution rules across the MCP and CLI interfaces.
The agent can invoke either interface as supported by its host.

The scientific-study APIs distinguish successful execution from independent
numerical acceptance. An upstream tutorial pin is not a blanket validation of
arbitrary parameters or anatomy. CA-14 adds source-bound report assembly and three complete experimental studies
with agent-authored scientific narratives and final PDFs. The renderer checks
file/value bindings; independent raw checks and human interpretation review remain
separate. The evaluation pipeline also generates comparison PDFs/reference figures,
which are labeled separately from the agent deliverables. General study composition
and unrestricted scientific reporting remain broader product goals.

CA-17 adds an experimental managed workspace around the supported study catalog:
agent-chosen frozen component plans, canonical output/state receipts, protected
simulation originals, separate measurements/figures, automatic pre-replay snapshots,
checkpoint recovery and versioned reports. CLI and MCP share this implementation.
The agent writes the scientific narrative; the core does not generate conclusions.
See [managed workflows](managed-workflows.md) for the exact contract and limits.
The separate development comparison does not revise frozen primary scores.

The project control center serves development tracking and milestone review.
Its roadmap and stage pages belong to project management.

## Verified MVP scope

CA-01 through CA-07 verified the pinned cell-to-tissue comparison on seven recorded agent hosts using a pre-provisioned simulator environment. The host evaluations cover AutoCARP installation and discovery, real simulation and replay, and handling of missing prerequisites, incomplete outputs, and unsupported requests. The [control center](../control_center/index.html) tracks those results.

Fresh-machine simulator setup remains a product goal. CA-09 adds experimental
cell, cable, 3D tissue, and prepared-organ study APIs, with direct-upstream
reference reproductions and an independently scored native-agent comparison.
This extends scientific coverage without implying physiological validation of
whole-heart models. The [README demo](../README.md#demo--default-tissue-vs-a-paced-cells-saved-state)
remains the verified original recipe.

## First workflow

Use the upstream [cell-to-tissue initialization](https://opencarp.org/documentation/examples/02_ep_tissue/03b_study_prep_init) tutorial. Run the default and saved-state variants directly to establish the reference. Record the exact openCARP, carputils, and example revisions. Record how each output measurement was extracted and justify tolerances from repeat runs on the target platform.

The Python core will validate a recipe and resolve it into a run plan. An execution stage will call the pinned carputils experiment and record logs and outputs. An analysis stage will check the cell-state handoff and extract measurements of initial voltage and intracellular calcium. Both the CLI and MCP server will call the core. Skills will explain recipe selection, inputs, and interpretation.

The run manifest should record the recipe revision, software versions, resolved settings with units, input fingerprints, run status, artifact paths, and replay instructions. Keep each run in its own directory. Add stages and state transitions when the first workflow exercises them.

## Verification

| Level | Verification |
| --- | --- |
| Every change | Pure Python tests for contracts, parsing, CLI behavior, and tracker consistency. |
| Execution changes | Use a controllable subprocess fixture to exercise failure, timeout, missing outputs, and retries. Verify that a failed cell stage prevents tissue execution. |
| Recipe or simulator changes | Run the pinned upstream workflow in a separately provisioned environment. Confirm the tissue configuration uses the expected saved state and compare recorded measurements across both variants. Replay from a clean run directory. |
| Host support | Run the shared evaluation below on each supported host version. Inspect tool calls, measured results, and replay. |

## Agent host compatibility

Use one set of user-facing [Agent Skills](https://agentskills.io/specification), one local stdio MCP server, and the same Python core behind MCP and the CLI. The existing project skill guides contributors. The distributable simulation skill will guide researchers using AutoCARP from their own projects. Keep recipes, validation, measurements, and run state in the core. Keep host integration files focused on skill discovery, server launch, and enablement.

Start with local stdio so each supported host can launch AutoCARP without a hosted service. The server process needs access to the simulator and the run directory. For a sandboxed or gateway deployment, verify access from the actual execution environment. For runs that need to survive a session ending, test that a fresh session can retrieve the run by ID. The persistent run directory is the source of truth for status and results.

Use the [portable Agent Plugins format](https://agent-plugins.org/) where the host supports the needed components. Reuse the same skill and server launch definitions in host-specific manifests or configuration where needed. Prefer documented setup over a custom adapter when it exposes the same workflow. The CLI is the fallback for hosts with shell access.

| Host | Proposed integration path |
| --- | --- |
| Codex | Pilot with a local skill and stdio MCP. Test the portable plugin bundle for distribution. [MCP setup](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) · [Portable bundle support](https://agent-plugins.org/compatible-clients) |
| Pi | Pilot with an Agent Skill and project stdio MCP configuration. Evaluate a Pi package for distribution. [Skills](https://docs.pi.dev/latest/skills) · [MCP](https://docs.pi.dev/latest/mcp) · [Packages](https://docs.pi.dev/latest/packages) |
| Claude Code | Plugin bundle carrying the shared skill and MCP server configuration. [Plugin overview](https://code.claude.com/docs/en/plugins/overview) |
| Grok Build | Try the same Claude-format skill and MCP bundle first. Add Grok-specific packaging only for differences found during installation or testing. [Plugin guide](https://github.com/xai-org/grok-build/blob/main/crates/codegen/xai-grok-pager/docs/user-guide/09-plugins.md) |
| OpenCode | Shared skill and project-local stdio MCP configuration. [Skills](https://opencode.ai/docs/skills) · [MCP](https://opencode.ai/docs/mcp-servers) |
| Hermes Agent | Portable Agent Plugins bundle with the shared skill and stdio MCP server. [Hermes plugin guide](https://hermes-agent.nousresearch.com/docs/guides/build-a-hermes-plugin) |
| OpenClaw | Portable Agent Plugins bundle in the embedded runtime. Test tool access and simulator availability on the gateway host. [Plugin bundles](https://docs.openclaw.ai/plugins/bundles) · [MCP](https://docs.openclaw.ai/tools/mcp) |

These are documented integration paths. Each AutoCARP support claim requires a clean installation and an end-to-end run on a recorded host version. Record the host and model versions, execution environment, and test results. Track successful skill and tool discovery separately from successful simulation.

1. **Pilot in Codex and Pi.** Install from a clean configuration, discover the skill and tools, and run the same plain-English task in fresh sessions.
2. **Extend to Claude Code, Grok Build, and OpenCode.** Reuse the same scientific and agent tests with their documented setup.
3. **Extend to Hermes Agent and OpenClaw.** Repeat the tests in the relevant runtime, including access to the run directory and result retrieval from a fresh session.

For each host, require a plan with resolved inputs, a successful comparison within the reference tolerances, evidence of the cell-state handoff, and a replay command that works independently through the CLI. Include missing prerequisites, incomplete outputs, and unsupported requests in the shared evaluation.

## Next evaluation

The [CA-09 native-agent benchmark](../evaluation/ca09/README.md) covers 13
scientific tasks with Pi and OpenCode, each using local Ergo with and without
AutoCARP. It freezes an installed wheel, skill hashes, task inputs, independent
references, budgets, and ordering before scoring. Cell/tissue execution,
measurement, restitution, calibration, clock-correct plotting, replay,
prepared-organ execution and compatible cell-state handoff are distinct tasks.
Both arms are denied repository/grader content. Failures and timeouts remain
in the denominators. Scientific breadth, host coverage, and installation
readiness are separate claims. See the [stage demo](../control_center/stages/ca-09/index.html)
for current status and actual reference results.

The [CA-08 paired evaluation](../evaluation/ca08/README.md) measures routine
use of the existing recipe in Pi with local Ergo, with and without AutoCARP.
Its [review page and report](../control_center/stages/ca-08/index.html) retain
all attempts, numerical checks, replay evidence, and agent-authored artifacts.
The simulator and host integration are prepared before those sessions.

Use the existing recipe as the baseline and exercise the full researcher journey from installation to replay. Report these outcomes independently for each evaluated host and platform:

| Check | Evidence |
| --- | --- |
| Plugin installation | Follow the user-facing instructions from a fresh host configuration. Record the steps, manual edits, and whether a fresh agent session discovers the skill and tools. |
| Simulator setup | Start in an environment without openCARP or carputils installed. Record how the agent guides installation and configuration, which steps the user performs, and whether the host reaches readiness. Also check discovery of an existing supported installation. |
| Routine use | Send the README prompt. Confirm the recipe and resolved inputs, inspect the scientific checks and source artifacts, and execute the returned replay independently. |

Keep the actual simulation results, commands, and environment in a demo linked from the tracker. For each new recipe, pin an upstream reference and record the measurements and tolerances required to verify it. Report host and recipe coverage at the versions tested.

## Scope after the first release

Add a bounded conduction-velocity search and use the [Niederer benchmark](https://opencarp.org/documentation/examples/02_ep_tissue/03g_study_resolution) to check numerical sensitivity. For organ-scale work, start from an existing reproducible case with prepared anatomy and reference results. Add cluster execution when that case needs it.
