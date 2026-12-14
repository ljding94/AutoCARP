# CA-08 · Does AutoCARP help an agent?

This pipeline compares Pi with local Ergo on the same cardiac tissue task,
with and without AutoCARP. It uses a pre-provisioned simulator. Three paired
trials alternate which arm starts first.

## Task and acceptance

Both arms receive the same prompt and pinned scientific reference, including
instructions for enabling upstream calcium output. Both have read, write,
edit, and bash tools. AutoCARP adds its researcher skill, MCP server, and CLI.
The baseline has skill discovery and MCP disabled. Each case uses a fresh
Pi profile, workspace, and run directory.

The evaluator prepares host integration before timing. It installs the
researcher skill explicitly, enables Pi's built-in MCP extension, and supplies
the repository MCP guide referenced by the skill. These trials measure use
after setup. They do not measure installability from a fresh machine.

The requested workflow compares default and saved-cell-state tissue
initialization, repeats it into fresh directories, and produces an analysis
document, plot source, figure, and a machine-readable artifact submission.
The evaluator snapshots the original run when the agent publishes its
original.json marker, before the agent repeats the experiment.

A complete task pass requires:

- Actual original and replay IGB outputs for both variants, with correct
  frame-zero Vm/Cai, units, node counts, and spatial uniformity.
- The expected state model and fingerprint, correct state configuration,
  and actual simulator state-load evidence.
- Separate replay artifacts with matching numerical fingerprints.
- Original run files retaining their hashes across replay.
- Reported measurements consistent with raw outputs.
- Agent-authored analysis.md, plot.py, figures.png, and submission.json.
- A completed agent response within the same wall-clock budget.

The evaluator reuses the CA-06 independent raw-file readers. The score for
the agent figure checks its presence as a PNG artifact. Its scientific
interpretation remains available for human review. The report independently
plots successful raw simulation outputs.

Three additional AutoCARP-only controls exercise missing prerequisites,
an incomplete run, and an unsupported model. They are reported separately
from the paired task-completion rates.

## Run

Prepare an installed AutoCARP wheel and a local host spec using the
[host evaluation setup](../ca06/README.md#host-spec). Record the commit that
built that exact wheel. Use the matching skill source and installed CLI/MCP.
The Pi provider must select ergo-local/ergo and a private/local endpoint.
Source the simulator environment before launching the pipeline.

From the repository root:

```bash
uv run --locked --with matplotlib==3.11.2 --with reportlab==4.4.5 \
  python -m evaluation.ca08.pipeline \
  --spec /absolute/path/to/local-host-spec.json \
  --output /absolute/path/to/AutoCARP/runs/ca-08-evaluation \
  --trials 3 --timeout 300
```

Use a fresh output directory for every evaluation. The protocol is written
before the first session. Each attempt writes its own verification and
transcript. The summary is updated after every attempt. A timeout stops the
agent process group and records a failed attempt.

An exit code of zero means the pipeline finished and wrote its reports.
Inspect the per-attempt outcomes for scientific and artifact acceptance.

To rebuild the report from recorded outcomes:

```bash
uv run --locked --with matplotlib==3.11.2 --with reportlab==4.4.5 \
  python -m evaluation.ca08.report /absolute/path/to/evidence-root
```

## Review

Open index.html or report.pdf in the output directory.

- protocol.json records the task, ordering, budgets, host/model, build
  fingerprints, and limitations.
- summary.json includes every paired attempt, measured outcomes, and controls.
- comparison.png/pdf show task completion, elapsed time, and tool calls.
- simulation.png/pdf show real tissue voltage maps and node traces.
- simulation.gif animates the 51 raw voltage frames, with deliberately slow
  playback. simulation-provenance.json records the source hashes and pins.
- Each trial directory links its transcript, independent checks, agent
  analysis and figures, before/after hashes, and original/replay outputs.

The agent writes the study analysis and its figure. The evaluator writes
the comparison, independent scientific preview, HTML index, and final PDF.
All evidence remains under runs/. Compact summary results can be published
on the CA-08 control-center stage after review.

To publish the compact PDF, images, numerical checks, and agent-authored
analyses to the stage page:

```bash
uv run --locked python -m evaluation.ca08.publish \
  /absolute/path/to/evidence-root control_center/stages/ca-08
```

Review generated files before committing. Raw conversations, local profiles,
and full simulation directories stay under runs/. Update the roadmap with
the observed outcomes and run python3 control_center/sync_roadmap.py.

## Interpretation

The experiment measures one pinned recipe on one model, host, and machine,
with a small number of trials. Simulator installation is supplied to both
arms. There is no manual assistance during scored attempts. Configuration
and discovery checks before the scored trials are recorded as preflight.

General-purpose shell access permits broad filesystem access. Baseline
skills and MCP are disabled, and recorded commands are checked for explicit
AutoCARP CLI/import usage. This is a practical local evaluation rather than
an operating-system sandbox comparison.

Failures count in the published outcome. Retries belong in a new evaluation
directory with their own protocol. Figure validity, interpretation quality,
and broader study coverage need human review and additional cases.
