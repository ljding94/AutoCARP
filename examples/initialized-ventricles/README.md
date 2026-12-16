# Paced-cell initialization of prepared ventricular anatomy

This experimental example asks your coding agent to complete a study using the
AutoCARP science skill and tools, including intermediate figures, a fresh replay
and its own final scientific report. It is a development workflow demonstration,
separate from native-agent efficacy scoring.

Install AutoCARP with the optional `[reports]` dependency and configure the
scientific Python/openCARP environment. Provide a prepared CARP mesh as `inputs/heart.pts`, `.elem`, `.lon`, explicitly in um. Use a fresh working directory and give your agent the
[study brief](task.md). Read the [reporting guide](../../docs/study-reports.md) and
[scientific skill](../../.agents/skills/autocarp-science/SKILL.md) for the artifact
contract. Ask your agent to copy [the snapshot helper](../shared/audit.py) into its fresh
workspace as `audit.py` before following the brief. This helper records hashes
without modifying the original simulation.

Review `plan.json`, each `original/*/study.json`, the `analysis/` measurements,
source-bound `figures/`, replay evidence and `report/report.html` / `report.pdf`.
Execution, file/value binding and independent numerical acceptance are separate.

The exact Pi/local Ergo development outcome is published in the
[CA-14 review](../../control_center/stages/ca-14/index.html).

For visual inspection, a 30 ms run is usually too short to show much wavefront
travel. The follow-up [CA-15 demo](../../control_center/stages/ca-15/index.html)
records 300 ms at the same 5 ms field interval (61 saved frames), retaining the
same model, paced-state preparation, mesh, 100 us time step and stimulus. It is
an observation-window extension, not a new validation claim. Use a fresh output
folder and measure the actual activation extent rather than assuming that the
whole mesh activates. The longer Pi study can be requested with the evaluation
runner's `--organ-duration-ms 300 --seconds 1200 --studies organ` options and a
matching independently prepared reference JSON; see the
[evaluation guide](../../evaluation/studies/README.md).
