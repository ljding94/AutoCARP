# Implementation and verification plan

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
| Agent release | Repeat a plain-English run in two host sessions. Inspect tool calls, measured results, and replay. Include missing setup, failed output, and unsupported requests. |

## Scope after the first release

Add a bounded conduction-velocity search and use the [Niederer benchmark](https://opencarp.org/documentation/examples/02_ep_tissue/03g_study_resolution) to check numerical sensitivity. For organ-scale work, start from an existing reproducible case with prepared anatomy and reference results. Add cluster execution when that case needs it.
