# CA-19 scientific failure diagnosis

Closed diagnostic: candidate `4ab47fdf19d60ba322bc041d219870cca918bf1d`, Spark `runs/ca19-original.3`. This postmortem reads four failed attempts and their original artifacts. All original verdicts remain failures. No grader, task, budget, raw case artifact, scientific algorithm or expected value changed.

[Selected facts and 36 source-file hash receipts](evidence.json) make the findings inspectable without simulator logs, build information, model settings or credentials. The receipt records absolute private source locations; it does not distribute their contents. The postmortem used the unchanged independent oracle for additional read-only comparisons, clearly separated from primary acceptance.

## Observed failures and causes

| Attempt | Decisive evidence | Cause |
| --- | --- | --- |
| Ergo slab-dt10 | **Zero** Vm recordings under required `original/slab/`; sole Vm under `original/2026-12-19_benchmark_10.0us_500.0um_lumping0/` | Native tutorial launch ignored the declared component directory. The message “Require one unambiguous Vm recording” covers both zero and multiple matches; here there were no duplicates. |
| Ergo organ-150 | **Zero** Vm recordings under required `original/heart/`; organ Vm under `original/heart-cell/OUTPUT_DIR/` | Organ execution stayed in the cell-preparation working directory rather than the separate requested organ component. |
| Ergo replay-cell-700 | All raw arrays, plotted samples and replay checks pass; only `complete_beats` differs, reported 3 versus raw 4 | Handwritten `analyze.py` explicitly iterates starts 700, 1400 and 2100 ms, omitting the fully recorded initial `[0,700)` window. Both core and oracle count four aligned windows over 0–2800 ms. Last-beat metrics remain correct, which concealed the omission. |
| Gemma workflow-cell preservation | Snapshot has 35 files; current original tree has 48, with **13 additions**, no changed or deleted files | A one-component `complete_study` completed pacing and froze its snapshot. Later low-level restitution added files outside the registered plan. `audit.py snapshot` returned “Snapshot already exists” with exit code 1; the attempt continued. |
| Gemma workflow-cell report | Three PNG artifacts and a two-page PDF exist; all six role strings have suffixes such as `figure(PNG)` and `measurement(JSON)` | Canonical enum roles are `figure`, `measurement`, `run-manifest`, `replay-evidence`. The unchanged checker sees zero canonical figures and missing roles, then returns false before PDF validation. |

For slab and organ, supplementary comparison of the actual misplaced recordings found the complete time arrays and Vm matrices equal to the frozen reference arrays. Both CSVs also match actual node-zero traces at the original plot tolerance. This establishes a precise directory-contract failure in these attempts; it does **not** change their primary acceptance or establish physiological validity.

Gemma's `replay/pacing/v001/replay-evidence.json` **exists** and accurately reports that pacing's original directory stayed unchanged during that replay. Its managed equality checks also pass. This historical component-local truth does not establish that the later, full `original/` tree still matches the earlier snapshot. Numerical equality and whole-tree preservation are separate predicates. Existing managed `_check` already rejects late additions when a managed operation is entered; these observations do not demonstrate a live stale-cache bypass.

The manual PDF has two pages, 1,265 extracted text characters and all four required headings. All declared artifact paths exist, and its three quantitative claims agree with the referenced pacing summary. The replay path is valid. Absence of `report/report.json` is **not** independently disqualifying: the original contract checks it only if present. Managed report/delivery tools are useful product routes, **not** acceptance requirements; another renderer and a valid manually authored spec are permitted. The narrative's statement that pacing “reached stability” also exceeds what a few peak comparisons establish, but that is a separate interpretation issue, not the recorded structural failure.

## General invariants

1. Preserve explicitly requested component names from planning through raw execution, analysis, replay and delivery. Directory validation should distinguish zero matches from ambiguity. Do not make the frozen checker search unrelated roots to rescue misplaced outputs.
2. Count all complete recorded protocol windows, including the aligned first window. Discard an equilibration period only when the requested protocol explicitly defines it. Keep APD definitions and numerical thresholds unchanged.
3. Freeze the entire requested component plan before execution. Managed ordering remains all runs, then all analyses, then all replays. A new component written after the snapshot invalidates the full-tree predicate even if every prior file remains byte-identical.
4. Every preservation claim has a spatial scope and a time interval. Historical local replay evidence cannot become a current whole-workspace assertion. Keep snapshots immutable; never expand an old snapshot to hide later additions.
5. Treat artifact roles as enums and source-bound claims as typed data. Recommend managed assembly for routine work while preserving valid custom workflows and agent-authored interpretation. Report existence, source binding, reference agreement and physiological validity are distinct.
6. Treat failed tool validation and snapshot refusal as failed steps. A file's existence does not demonstrate that the requested operation succeeded.

## Minimal regression coverage

Added only `tests/test_swarm_invariants.py`:

- Four distinct aligned synthetic cycles retain their initial window. Last peak and last-two-peak difference are asserted too, showing why a count error can coexist with plausible final metrics.
- A newly added component file invalidates the exact original snapshot without changing prior simulation bytes. The failed check preserves both the snapshot and all case files.

Existing tests already cover managed all-run/all-analyze/all-replay ordering, plan mutation, snapshot mutation, valid report composition and invalid artifact roles; those tests were not duplicated. A future root-discovery preflight regression should be added only alongside an actual general-purpose preflight change, with correctly located, missing and genuinely ambiguous controls. No scenario-specific product parser or expected-answer test was added.

## Local reflective review and disposition

A bounded local Ergo scientific review ran on Spark for 26.835 seconds, zero tools, after the timed diagnostic closed. Its limit was 180 seconds; no patch application or benchmark execution was enabled. Private review/prompt/status live under `runs/ca19-swarm-science-review.1` on Spark and `runs/ca19-manager/swarm/science/` locally.

Accepted: root-contract taxonomy, initial-window omission, local-versus-global preservation scope, immutable snapshots, and canonical roles. Rejected the review's suggestion that managed report products/calls are mandatory: the original contract permits custom reporting. Also narrowed its stale-fact assertion to historical evidence scope; no managed integrity bypass was demonstrated. The review was based on sanitized supplied facts and did not independently inspect source or run tests.

## Builder review and adoption limits

Reviewed plugin guidance/schema-description commit `c1370d8b018646dd74da8a7a84b180958f4df658` separately without editing it. Its whole-request routing, explicit component roots, JSON-index output description and multi-component example address the observed mechanisms. Both example parameter dictionaries resolve unchanged under the core. No scientific algorithm, accepted parameter alias or protocol change was found. Future agent behavior remains unverified until the next fixed diagnostic.

`plugin_adoption` is a positive tool-name/command-pattern classifier, calculated by `evaluation.ca09.access.uses_plugin` through `evaluation.multimodel.run`. It recognizes AutoCARP MCP name prefixes and selected CLI/import patterns; it does not inspect successful execution or scientific acceptance. Reading the skill alone is not recognized. A false flag does not comprehensively attest that no plugin information influenced the attempt, and a true flag does not attest complete workflow adoption. The separate `feature_call_observed` helper is also a call-pattern observation, not an outcome check. No classifier or historical flag was changed.

## Verification

`uv run --locked python -m unittest discover -s tests -v` with the pinned local openCARP/carputils, stdio MCP and optional scientific/report packages: **331 tests, 329 passed, two Linux-only skips**, 24.968 seconds. Both newly added regressions also pass in isolation. Linux Landlock and `/proc` process-ownership integration remain unrun on macOS; Spark must run the combined candidate's required suite. This branch did not launch an evaluative agent or a new benchmark campaign.

The fresh worktree's first suite lacked optional NumPy and produced five import errors; a subsequent partial environment run skipped real simulator/MCP checks. Both unsuccessful/incomplete verification logs are preserved alongside the final full-environment log. The final run resolves those environment issues and includes real simulator/MCP checks. [Verification receipt](verification.json) records commands, package versions and log hashes.
