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

Question: Does the prescribed cable calibration reach its requested speed, and what propagation
is recorded in a separate pinned 3D slab? These are distinct experiments with different protocols.
1. Run conduction-velocity -> original/calibration: model=tenTusscherPanfilov,resolution_um=200,
   velocity_m_per_s=0.55,converge=1. Analyze results.dat -> analysis/calibration.json;
   plot-cv -> figures/calibration with target_m_per_s=0.55. Preserve iteration outputs.
2. Run niederer -> original/slab: dx_um=500,dt_us=20,duration_ms=60.
   This slab retains its own pinned ionic model/initial state/conductivities; DO NOT claim the
   cable calibration conductivities were applied to it. Inspect study.json/resolved inputs.
3. Analyze the slab's real vm.igb clock -> analysis/slab-info.json and activation at 0mV ->
   analysis/activation.json, retaining full node activation data separately as requested by API.
   Locate the matching actual generated .pts file under original/slab; coordinates explicitly um.
   Plot-activation -> figures/activation; animate -> figures/propagation with fps=10 and
   frame_stride=1; plot a zero-based node0 trace -> figures/vm. All through AutoCARP.
4. Replay original/slab -> replay/slab; compare original/replay Vm IGB bytes and use recorded
   replay evidence for original preservation. Write analysis/replay.json booleans.
5. Write analysis/summary.json:
   calibration:{speed_m_per_s,intracellular_conductivity_S_per_m,extracellular_conductivity_S_per_m},
   slab:{nodes,frames,time_end_ms,last_activation_ms},
   replay:{original_preserved,numerical_replay_equal}.
Report achieved speed, real field output interval, and gray/unactivated nodes. A single discretization
is not a mesh/time-step convergence study. Include three PNG figures plus the GIF.
