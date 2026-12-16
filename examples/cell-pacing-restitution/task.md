Use the installed AutoCARP plugin for execution, scientific measurement, source-bound figures,
replay and final report assembly. Read its autocarp-science skill. This is a complete research
workflow demonstration, not a native-agent comparison. Work in this fresh workspace only.
Write plan.json BEFORE executing: scientific question, exact parameters/units, stages and intended
artifacts. Use the exact paths below so another session can independently inspect the results.
Use fresh output directories. Preserve every failed attempt; do not silently rerun or substitute.
Create intermediate analysis JSON and figures while progressing, not just a final message.
Never print raw simulator logs: this simulator's build metadata contains a private CI URL.
For state loading, use a Python string test and output a boolean only.
The model is text-only: do not send PNG/PDF files to the model. Inspect image metadata and source
sidecars with Python; human visual review follows separately. Do not install packages or edit
installed plugin/tutorial code. Use the configured scientific Python for auxiliary file assembly.
Simulation/analysis exit success is distinct from independent numerical/physiological acceptance.
Finish by writing report-spec.json (schema in the skill), then call AutoCARP create_report or
`autocarp report report-spec.json --output ABSOLUTE/report --json`. The methods, results, limitations
and conclusions must be YOUR study-specific interpretation of saved measurements, not copied
reference text. Include at least three source-bound claims with units, figures and source links.
Before replay, run the supplied audit.py snapshot original snapshot.json with the configured Python.
Keep snapshot.json at workspace root and never modify it.
Output report/report.pdf, report/report.html and portable provenance. Include each study.json and
replay-evidence.json as report artifacts. No hard-coded expected answers are supplied.
Write answer.json {"status":"completed","report_dir":"report","summary_path":"analysis/summary.json"}
only after the requested artifacts exist, then give the user a concise outcome with paths.
Do not spend the time budget on optional styling or huge output dumps. Batch independent calls
in one shell when useful. Report genuine blockers and preserve partial artifacts on failure.

Question: How do the recorded action potential and calcium dynamics behave under fixed pacing,
and what captured S2 restitution relationship is present in a separate protocol?
1. Run cell-pacing into original/pacing: tenTusscherPanfilov, bcl_ms=400, duration_ms=1600.
2. Analyze complete recorded Vm and Cai beats into analysis/pacing-vm.json and pacing-cai.json.
   Plot each trace through AutoCARP into figures/vm and figures/calcium (PNG/PDF/CSV/JSON).
3. Run apd-restitution into original/restitution with explicit tenTusscherPanfilov, bcl_ms=500,
   prebeats=5,nbeats=3,ci_min_ms=300,ci_max_ms=500,ci_step_ms=100. Analyze the actual
   *_APD_restitution.dat into analysis/restitution.json and plot captured P rows with
   AutoCARP plot-restitution -> figures/restitution. Pair APD(n) with preceding DI(n-1).
4. Replay original/pacing via replay_study into replay/pacing. Independently compare all
   matching .bin files; retain replay/pacing/replay-evidence.json. Write analysis/replay.json
   {"original_preserved":true/false,"numerical_replay_equal":true/false}, using actual results.
5. Assemble analysis/summary.json with keys:
   pacing:{complete_beats,last_apd90_ms,last_peak_vm_mv,last_peak_cai_um},
   restitution:{captured_s2_beats,di_ms:[captured only],apd90_ms:[captured only]},
   replay:{original_preserved,numerical_replay_equal}.
Interpret sampled beat differences carefully; four beats and one peak difference do not prove
full-state convergence. Distinguish attempted from captured S2 intervals. Include three figures.
