# CA-14: complete agent-led development studies

These checks exercise the researcher's complete workflow, separately from the
frozen CA-12 efficacy benchmark. Pi uses the configured local Ergo model on
Spark; there is no cloud fallback. The agent receives task/protocol instructions
and scientific inputs, without the independent expected answers or grader.

The three [briefs](protocol.py) cover:

- Cell pacing and calcium measurements, a separately specified short restitution
  protocol, source-bound traces/curve, pacing replay and an agent-authored report.
- Cable CV calibration and a separately configured 3D slab, real-clock activation
  analysis, saved-frame movie, slab replay and a report distinguishing protocols.
- Compatible paced DrouhardRoberge state transfer into prepared ventricles,
  actual log/load and initial-field evidence, partial activation, replay and report.

A `plan.json` must precede execution. The agent writes the report narrative and
JSON spec; AutoCARP renders it. Independent verification recomputes raw metrics,
protocols, CSV clocks/values and replay equality, then reports its verdict outside
the agent-authored document. Human review of the figures, PDF and conclusions
follows. A generated PDF alone does not pass acceptance.

## Run on Spark

Use a separate installed candidate and a committed evaluator checkout. Prepare
matching direct-upstream numerical references and record their exact sources,
software versions, parameters and tolerances before launching agent sessions.
The retained BCL600 restitution reference is not an answer key for BCL500. The
new exact BCL500/CI300..500/step100 reference has one captured premature response;
that supports a captured point, not a full restitution relationship.

```sh
# Independent preparation; configure the pinned simulator/scientific Python first.
python -m evaluation.studies.prepare \
  --references /absolute/direct-upstream-reference-root \
  --output /absolute/fresh-study-references

python -m evaluation.studies.run \
  --spec /absolute/candidate-spec.json \
  --output /absolute/fresh-demonstrations \
  --mesh /absolute/prepared/heart \
  --references /absolute/independent/expected.json \
  --studies cell --seconds 480 --tools 100
```

Launch through `evaluation.remote.job` with a separate outer deadline so it
continues after SSH disconnects. First review the cell study; run tissue and
organ after its integration check. The default per-study bounds are 480 seconds,
100 tool calls and five identical calls without artifact progress. There is no
evidence early-stop: the agent must finish its report and response. All attempts
use fresh directories; no automatic retries. Later corrections are separate
labeled development attempts, never replacements for a failed run.

The harness reuses project-scoped Linux Landlock isolation from CA-12. The
candidate runtime, scientific tools and explicit inputs are readable; the grader,
reference values and other cases remain hidden. Input files and the installed
candidate are checked for mutation. This is workflow isolation, not a hostile-code
or network sandbox. The original CA-12 runtime, cohort and grades remain unchanged.

`protocol.json` records task briefs, limits, source commit/diff hash, installed
candidate identity and input/reference hashes. Each attempt retains its raw event
log, termination reason, original/replay outputs, figures, authored report spec,
PDF/HTML and independent `verification.json`. Failed attempts stay visible.
The repository publishes only compact redistributable report/figure/evidence
bundles, with full raw artifacts retained on Spark under `runs/`.

### Longer prepared-heart observation

`run` accepts `--organ-duration-ms` (default 30; integer multiples of 5 ms,
30–600 ms). This changes only the organ brief's observation window and saved-frame
movie playback; the independent checker requires the corresponding full IGB
clock. Cell/tissue protocols and the 30 ms default remain reproducible. Supply
an independent reference for the requested duration; a 30 ms reference is not
valid for a 300 ms study. Use `--seconds 1200` for the 300 ms simulation plus its
fresh replay on Spark. Simulation output remains every 5 ms; movie playback is
10 saved frames/s for extended runs, explicitly distinct from biological time.
The CA-15 follow-up retains the 30 ms study rather than replacing it.
