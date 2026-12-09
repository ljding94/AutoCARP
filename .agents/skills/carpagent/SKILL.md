---
name: carpagent
description: Work in the CarpAgent repository on openCARP environment discovery, the planned cell-to-tissue workflow, or verification of its roadmap and results.
---

Read the root `AGENTS.md` and `src/carpagent/control_center/roadmap.json` for the current work item and supported capabilities.

For setup diagnostics, use `uv run --locked carpagent doctor --json`. A detected executable is evidence of a PATH match. The pinned reference workflow must establish simulator identity, supported versions, and whether the environment can complete a run.

The first recipe compares default tissue initialization with tissue initialized from a paced cell's saved state. Use the [official example](https://opencarp.org/documentation/examples/02_ep_tissue/03b_study_prep_init) and the repository's `docs/implementation.md`. Use the recorded state-file handoff and extracted outputs as evidence for simulation claims. Read the tracker before offering to launch a recipe or use MCP.
