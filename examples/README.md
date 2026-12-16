# Agent examples

Use these examples to run openCARP studies through AutoCARP from a coding
agent. Each runnable example provides a prompt, setup instructions, and
artifacts to inspect. Local configurations, transcripts, and simulation
outputs belong under `runs/`.

Start with [cell-to-tissue](cell-to-tissue/README.md). It works interactively
with a configured supported host and includes a Pi + local Ergo runner.

For a measured comparison, use the [paired Pi evaluation](../evaluation/ca08/README.md).
Its [review page](../control_center/stages/ca-08/index.html) includes every
attempt's analysis and figure, independent checks, an animated tissue
simulation, and a downloadable evaluation PDF.

## Complete experimental studies

These agent briefs combine execution, intermediate analysis/visualization,
independent replay and an agent-written final report. Install the optional
`AutoCARP[reports]` renderer and configure the scientific Python first.

- [Cell pacing and captured restitution](cell-pacing-restitution/README.md)
- [Cable calibration and 3D tissue activation](tissue-calibration-activation/README.md)
- [Compatible cell-state initialization of prepared ventricles](initialized-ventricles/README.md)

[CA-14 review and actual artifacts](../control_center/stages/ca-14/index.html).
These are development examples, separate from native-agent comparison scores.

## Example catalog

The upstream examples supply executable carputils experiments. AutoCARP
adds recipe planning, provenance, scientific verification, and agent access.
The catalog below records the development sequence and proposed artifacts.
Each additional recipe needs a pinned reference and numerical checks before
it earns runnable status.

| Example | AutoCARP status | Review artifacts |
| --- | --- | --- |
| [Cell-to-tissue initialization](cell-to-tissue/README.md) | Runnable | Vm/Cai measurements, state-load evidence, transcript, original run, and independently verified replay |
| [Single-cell pacing and limit cycle](https://opencarp.org/documentation/examples/01_ep_single_cell/01_basic_bench) | Experimental pacing demo; full limit-cycle validation pending | Voltage/calcium traces and beat-to-beat convergence analysis |
| [APD restitution](https://opencarp.org/documentation/examples/01_ep_single_cell/02b_apd_restitution) | Experimental captured-point demo | Pacing protocol, restitution curve, and APD measurement table |
| [Conduction-velocity tuning](https://opencarp.org/documentation/examples/02_ep_tissue/03a_study_prep_tunecv) | Experimental tissue study | Target/measured CV, conductivity history, and convergence plot |
| [Numerical discretization benchmark](https://opencarp.org/documentation/examples/02_ep_tissue/03g_study_resolution) | Single-resolution slab demonstrated; sensitivity pending | Activation-time comparisons, numerical sensitivity, and runtime plots |
| [Electrical mapping](https://opencarp.org/documentation/examples/02_ep_tissue/06_lats) | Planned | Spatial activation maps and measurements linked to source outputs |
| [Extracellular potentials](https://opencarp.org/documentation/examples/02_ep_tissue/07_extracellular) | Planned | Electrode configuration and simulated potential traces |

## Developing an example

Keep reusable prompts and walkthroughs in `examples/<name>/`. Put scientific
and execution logic in the shared Python core and reuse the existing
evaluation harness for agent transcripts, independent checks, and replay.

For every new runnable recipe, record the upstream revision, simulator and
carputils versions, resolved inputs and units, reference measurements, and
tolerances. Give each attempted evaluation a fresh evidence directory.
Link the demo and evidence from the tracker.

The intended integrated study combines cell preparation, state transfer,
tissue propagation, and activation mapping, with intermediate figures and
a final `report.pdf`. CA-14 demonstrates three bounded complete studies with intermediate figures and
agent-authored final PDFs, including compatible cell-state transfer into prepared
ventricles. General study composition and broader validation remain pending. See the [product spec](../docs/implementation.md).
