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

Question: Can a compatible paced-cell state be transferred into this prepared ventricular mesh,
and what partial activation is actually recorded in its short pacing window?
The provided inputs/heart.pts,.elem,.lon are prepared biventricular anatomy with coordinates um.
1. Run cell-pacing -> original/cell: model=DrouhardRoberge,bcl_ms=500,duration_ms=1000.
   Analyze Vm -> analysis/cell.json and plot -> figures/cell. Locate its actual final .sv file;
   inspect its model with AutoCARP-compatible state parsing; never use a state of another model.
2. Run organ-pacing -> original/heart: model=DrouhardRoberge, mesh_prefix=ABSOLUTE/inputs/heart,
   initial_state=the new cell .sv, coordinate_unit=um,duration_ms=30,dt_us=100,
   field_interval_ms=5,conductivity_S_per_m=0.2,stimulus_depth_mm=6. The API retains its
   pinned strength100,duration2ms stimulus. Do not change these or run a substitute.
3. Measure mesh-info -> analysis/geometry.json; igb-info -> analysis/heart-info.json;
   activation0mV -> analysis/activation.json with the full node array as a separate artifact.
   Plot-activation -> figures/activation and animate actual fields -> figures/propagation
   (fps=2,frame_stride=1). Use input mesh points and explicit coordinate_unit=um.
   Verify actual simulator state-load message using a boolean only, and verify every frame-zero
   voltage equals the newly paced saved-state Vm within 0.001mV. Write analysis/state-transfer.json
   {state_model,state_loaded,frame_zero_vm_mv,state_vm_mv,all_initial_nodes_match}.
4. Replay original/heart -> replay/heart; compare actual Vm bytes, preserve originals. Write
   analysis/replay.json with original_preserved and numerical_replay_equal booleans.
5. analysis/summary.json:
   state_transfer:{state_model,state_loaded,frame_zero_vm_mv,time_end_ms,all_initial_nodes_match},
   activation:{activated_nodes,unactivated_nodes,first_activation_ms,last_activation_ms},
   replay:{original_preserved,numerical_replay_equal}.
Explain compatible model/state transfer, the coarse prepared anatomy, isotropic conductivities,
placeholder fibers and partial 30ms activation. No physiological/clinical validation or full-heart
activation claim. Cell trace, activation PNG and GIF poster provide at least three PNG figures.
