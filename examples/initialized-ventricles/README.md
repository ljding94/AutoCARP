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
