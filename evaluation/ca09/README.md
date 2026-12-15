# Multiscale native-agent comparison

Current status: the long cohort is stopped for runtime redesign. It preserved
56 completed records, including a balanced first pass of 52 across all 13 tasks,
two hosts and both arms. The planned 156 attempts are incomplete; no final
multiscale efficacy claim is made. The earlier 19-record interrupted cohort
remains excluded and archived separately. Reference simulations remain available.

## Default: bounded development check

Use this short check while changing the plugin. It runs Pi with local Ergo,
with a 60-second / 30-tool limit per case, a repeated-call cutoff, and a
five-minute session budget. It stops a case when independently checked requested
artifacts are ready. The true process exit status and agent completion are
recorded separately from artifact acceptance. Expected controlled termination
is not presented as a normal agent completion.

Prepare the simulator, local spec and reference inputs as described below;
installation and reference preparation are separate from the timed check.
Both macOS and Linux have project-scoped isolation adapters. Use the
[remote execution setup](../remote/README.md) to run Pi and the complete
evaluation process on Spark independently of your laptop.

```bash
uv run --locked --with numpy python -m evaluation.ca09.quick \
  --spec /absolute/local-spec.json --output /absolute/fresh-quick-root \
  --references /absolute/reference-root --mesh /absolute/CARP-mesh-prefix \
  --sheet /absolute/reference-sheet/vm.igb
```

The default four cases cover fresh cell execution, cached tissue conduction
analysis, anatomical mesh geometry and cached organ activation analysis.
Use `--tasks organ-geometry` for a single focused case, `--host opencode` for
that host, or `--compare` for both arms with a ten-minute total budget.
Inspect `summary.json`, each `result.json`, `termination.json` and original
raw events. A nonzero runner exit means not all planned cases were accepted.
Do not use these single-attempt development checks as evidence of comparative
efficacy, fresh organ execution or complete multiscale workflow coverage.

The full research study below is an explicit, potentially long operation;
it is not the normal development loop. Its original frozen scoring remains
unchanged. No stopped cohort is silently retried or redefined as complete.

Protocol version 3 stops the entire cohort when the local model is unavailable
or wall/monotonic timing differs by more than five seconds. It makes peak
differences explicitly absolute, rejects non-object answers as failed attempts,
and protects inputs outside the project from writes. It accepts uniquely named,
confined plot submissions in subdirectories and configures both arms for the
text-only Ergo connection. OpenCode denies image/PDF read-tool attachments;
Python-based data and image-metadata checks remain available in both arms.
The runtime wheel excludes
the project control center and evaluation evidence. The new live-host preflight
and separate controls are recorded in their own evidence directories.

The pinned OpenCode model configuration and image-read behavior were checked
against [v1.14.28 provider source](https://github.com/anomalyco/opencode/blob/v1.14.28/packages/opencode/src/provider/provider.ts)
and [read-tool source](https://github.com/anomalyco/opencode/blob/v1.14.28/packages/opencode/src/tool/read.ts).
Unscored probes verified a direct Pi MCP call and a recoverable OpenCode image
denial. The fourth preflight also retained a real Pi CSV-layout error; no
scientific failure was reclassified as correct merely because it had a figure.

This evaluation compares the same coding agent with and without AutoCARP.
The primary treatments are native general tools and the full AutoCARP
scientific skill suite, CLI, and MCP. Both use local Ergo. Pi and OpenCode
are evaluated separately with fresh profiles and nested clean Git workspaces.

The task set covers changed cell pacing, APD90, intracellular calcium,
captured restitution responses, original/replay preservation, cable speed,
CV calibration, a 3D Niederer simulation, spatial-field plotting, anatomical
mesh geometry, partial ventricular activation, prepared organ pacing, and a
paced-cell-to-organ state transfer. These are different tasks, not repeated
host checks of one initialization example.

The anatomical demonstration uses the mean biventricular mesh from
[Zenodo 4419783](https://doi.org/10.5281/zenodo.4419783), CC BY 4.0. Its
478,820 nodes and 2,555,157 tetrahedra are coarse, its supplied fiber vectors
are placeholders, and conductivities are isotropic. A short partial-activation
run tests execution, data interpretation and compatible state transfer.
It does not establish physiological accuracy or whole-heart clinical utility.

## Protocol

- Freeze tasks, reference measurements, source/build hashes, budgets, hosts,
  and ordering in protocol.json before the first scored session.
- Both arms receive the same scientific request, raw inputs, upstream sources,
  environment instructions, and general read/write/edit/bash capabilities.
- The native arm has no AutoCARP skills, MCP, CLI path, or Python import path.
  macOS project-scoped filesystem rules deny repository/grader access to both arms and deny the installed AutoCARP runtime to native arms. Task inputs and the treatment runtime are explicit exceptions. Metadata traversal is allowed so host credential/config resolution works. Access elsewhere on the machine is not fully hermetic.
- Alternate arm order across tasks/repetitions and host order across repetitions.
  Sessions are sequential to avoid concurrent agent inference confounding.
- No manual assistance during scored attempts. Every failure counts. Preflight
  attempts are explicitly labeled and stored separately.
- The independent NumPy oracle never imports AutoCARP scientific functions.
  It checks raw execution artifacts as well as requested answers.
- Plotted CSV time/value arrays must agree with actual IGB data. A PNG alone
  does not establish scientific figure or interpretation correctness.
- Report task- and host-level acceptance, discordant paired outcomes, elapsed
  time and tool calls. Treat the task set and small repeat counts as descriptive
  evidence. Do not promise an improvement before observing it.

The runner also accepts skills and cli arms for subsequent component ablations.
Their availability is recorded explicitly; the primary comparison is native
versus autocarp. Host setup and simulator installation are supplied before timing.
A fresh-machine installation evaluation remains separate.

## Run

Prepare the pinned reference studies, public mesh conversion, installed candidate
wheel, and local host specification. Keep data under data/local/ and all raw
execution evidence under runs/. The local spec follows evaluation/ca06 and
adds opencode.binary and opencode.base_url for the same local Ergo endpoint.

The reference preparer invokes upstream experiments directly, outside timed
agent sessions. It verifies tutorial file hashes and keeps exact commands and
resolved parameters. It does not call AutoCARP's study or measurement functions.
Set `AUTOCARP_OPENCARP_ROOT`, `AUTOCARP_CARPUTILS_PYTHON`, and
`AUTOCARP_CARPUTILS_SETTINGS` to the pinned simulator environment, then run:

```bash
uv run --locked --with numpy --with meshio==5.3.5 \
  python -m evaluation.ca09.prepare --output runs/fresh-ca09-references \
  --download-mesh data/local/fresh-ca09-heart
```

Alternatively use `--mesh /absolute/prepared/heart` with a CARP prefix in um.
The download is checksum verified, CC BY 4.0, and attributed in conversion.json.
Provide `--sheet` with the raw default-variant tissue Vm from the original
pinned cell-to-tissue recipe; its IGB header and bytes are fingerprinted.
Reference preparation was checked against the original independent runs:
all 13 task reference measurements reproduced exactly.

```bash
uv run --locked --with numpy --with matplotlib==3.11.2 --with reportlab==4.4.5 \
  python -m evaluation.ca09.benchmark \
  --spec /absolute/local-spec.json --output /absolute/fresh-evidence-root \
  --references /absolute/reference-root --mesh /absolute/CARP-mesh-prefix \
  --sheet /absolute/reference-sheet/vm.igb \
  --hosts pi,opencode --arms native,autocarp --trials 3 --timeout 180
```

Use --preflight and a separate output root for unscored discovery checks. The early unisolated preflight revealed repository/grader leakage; the second exposed Pi metadata-resolution restrictions. Neither is part of scored performance.
--tasks selects an explicitly recorded subset. No failed scored attempts are
removed or silently retried. The summary updates after every attempt.

Open index.html or report.pdf in the output directory. Preserve protocol.json,
summary.json, every verification.json and transcript, raw outputs, agent answers,
figure sources, and replay snapshots. Freeze and publish a compact stage demo
once review is complete. Existing CA-08 results remain unchanged.

After the complete primary cohort, run the separate AutoCARP-only controls
so they do not contend for local model inference during matched attempts:

```bash
uv run --locked --with numpy python -m evaluation.ca09.controls \
  --spec /absolute/local-spec.json --output /absolute/fresh-control-root \
  --benchmark /absolute/completed-evidence-root --timeout 120
```

Their protocol is frozen separately before the first control. They check
missing prerequisites, a truncated IGB, and refusal to substitute a model
for the original verified recipe. No control enters the native-agent rates.

Rebuild the report and publish a compact, source-bound review stage:

```bash
uv run --locked --with numpy --with matplotlib==3.11.2 --with reportlab==4.4.5 \
  python -m evaluation.ca09.publish /absolute/completed-evidence-root \
  control_center/stages/ca-09 --previews /absolute/scientific-preview-root
```

The publisher rejects preflights and incomplete cohorts. It retains every
attempt's checks, answer, tool calls, small submitted artifacts and raw-file
hashes. Full transcripts and simulations remain locally under runs/. Upstream
build URL credentials are redacted from public text. Figures and PDF are
evaluator-generated; their provenance is distinct from agent deliverables.
