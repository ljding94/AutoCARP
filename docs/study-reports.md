# Agent-authored study reports

AutoCARP's experimental scientific workflow can package an agent's own methods,
results, limitations and conclusions as a portable HTML/PDF study report. The
agent executes the simulation and analysis tools, chooses its figures, writes
the narrative and supplies exact references for numerical claims. AutoCARP
checks those file/value bindings and renders the document. Independent numerical
acceptance and human interpretation review remain separate.

Install the optional renderer in the AutoCARP environment:

```sh
uv pip install '.[reports]'
```

This pins ReportLab 4.4.5. The CLI and MCP use the same core. If reporting is
installed in a separate Python, set `AUTOCARP_REPORT_PYTHON` to that interpreter.
The configured scientific Python remains a fallback. Plotting operations use
`AUTOCARP_CARPUTILS_PYTHON` with NumPy, matplotlib and Pillow.

## Researcher experience

Ask an agent with the `autocarp-science` skill to execute a supported study,
retain its raw results, analyze and visualize them, perform a fresh replay,
and write a source-linked report. Review the resolved protocol and its limits.
The agent should give you `report/report.html`, `report/report.pdf`, intermediate
figures and numerical JSON, original run manifests and replay evidence.

The new `create_report` MCP tool accepts `spec_path` and `output_dir`. The shell
interface is:

```sh
autocarp report /absolute/workspace/report-spec.json \
  --output /absolute/workspace/report --json
```

The output directory must be fresh. The original spec and scientific evidence
are preserved. `report.json` retains the agent's validated specification exactly;
`provenance.json` records its SHA-256 and all copied artifact hashes/paths.
Portable source assets live in `assets/`. HTML uses those relative paths.
The JSON result returns document paths, sizes and hashes.

## Source-bound claims

The complete schema and a programmatic example are in the
[scientific skill](../.agents/skills/autocarp-science/SKILL.md#assemble-your-study-report).
Every numerical claim identifies a JSON artifact and an RFC6901 pointer. The
agent reads the exact value from that file, rather than retyping a rounded
number. Booleans are distinct from numbers; finite arrays are supported.
Declared images, measurement JSON, study manifests and replay evidence must
exist within the specification's workspace. Raw simulator logs/binaries are
kept in the private run tree rather than embedded in reports.

The assembler labels its authorship/verification boundary explicitly:

> Agent-authored interpretation. Evidence binding checks file/value consistency;
> independent scientific acceptance is separate.

An internally consistent JSON file can contain a wrong measurement. The
[development-study checker](../evaluation/studies/verify.py) therefore recomputes
quantities independently from raw bench/IGB files, checks the resolved protocols,
compares plot CSV values/clocks and confirms replay equality and preservation.
The evaluator's verdict is published separately from the agent's document.

## Intermediate visualizations

`analyze_output` / `autocarp science` provide `plot` (Vm/Cai trace),
`plot-restitution` (captured P rows versus preceding DI), `plot-cv` (actual `table.dat` calibration
iterations, or an explicitly labeled summary when history is absent), `plot-activation` (upward-threshold crossing map) and `animate`
(actual saved Vm frames). Each has PNG/PDF/CSV/JSON outputs; movies add GIF.
Spatial views sample at most 8,000 actual mesh nodes, retain selection IDs and
explicit coordinate units, and label themselves point clouds. No missing frame
is synthesized. Activation maps leave nodes that never crossed unactivated.
The source JSON records the actual IGB clock and playback frame selection.

The prepared-heart workflow is a short isotropic anatomical execution example
with placeholder fibers. A source-linked document or an attractive animation
does not establish physiological validation or numerical convergence.
