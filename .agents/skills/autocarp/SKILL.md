---
name: autocarp
description: Contribute to AutoCARP, diagnose its openCARP environment, or verify a cell-to-tissue run and its integration handoff.
---

Read the root `AGENTS.md` and `control_center/roadmap.json` for the current work item and supported capabilities. Use the relevant instructions in the [build guide](../../../docs/build-guide.md).

For setup diagnostics, use `uv run --locked autocarp doctor --json`. A detected executable is evidence of a PATH match. The pinned reference workflow must establish simulator identity, supported versions, and whether the environment can complete a run.

The first recipe compares default tissue initialization with tissue initialized from a paced cell's saved state. Use the [pinned reference](../../../docs/reference/cell-to-tissue.md) for simulator provenance, expected measurements, units, and tolerances. Use the actual load of `INIT.sv` and the measured tissue outputs as evidence for scientific claims.

For the [CA-03 and CA-04 handoff](../../../docs/build-guide.md#contract-for-ca-03-and-ca-04), pass the runner-generated v1 manifest directly to the validator. Independently run and replay the real comparison from a clean checkout. Confirm that both runs pass scientific verification and the replay preserves the original run artifacts.

When closing a work item, give the user the [stage demo](../../../docs/build-guide.md#show-a-demo-at-each-stage) with the tested commit, exact command, observed result, and artifact paths. Use the live tracker to identify available recipes and tools before offering to run one.
