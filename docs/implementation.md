# Implementation and verification plan

## Product goal

A researcher should be able to describe a supported experiment in plain language and have their preferred agent check the environment, select a documented recipe, resolve its parameters and units, run openCARP through carputils, and explain the verified outputs. Every successful run includes a manifest and replay instructions. The agent reports missing prerequisites or an unsupported experiment when it cannot produce a verified result.

AutoCARP is a local-first integration for research and teaching. The simulator is installed separately. The first release supports a pinned reference workflow and a documented local environment. The same workflow should also be runnable by a person from the CLI.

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

## Scope after the first release

Add a bounded conduction-velocity search and use the [Niederer benchmark](https://opencarp.org/documentation/examples/02_ep_tissue/03g_study_resolution) to check numerical sensitivity. For organ-scale work, start from an existing reproducible case with prepared anatomy and reference results. Add cluster execution when that case needs it.
