"""Plain-language multiscale development study briefs and explicit output contracts."""
from pathlib import Path

COMMON = '''Use the installed AutoCARP plugin for execution, scientific measurement, source-bound figures,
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
'''


def tasks(mesh, organ_duration_ms=30):
    if isinstance(organ_duration_ms, bool) or not isinstance(organ_duration_ms, int) or not 30 <= organ_duration_ms <= 600 or organ_duration_ms % 5:
        raise ValueError("Organ demo duration must be an integer multiple of 5 ms from 30 to 600")
    mesh = Path(mesh)
    inputs = {ext: str(mesh.with_suffix('.'+ext)) for ext in ('pts','elem','lon')}
    return [
      {'id':'cell','title':'Cell pacing and captured restitution','scale':'cell','inputs':{},'expected':{},
       'prompt':COMMON+'''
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
'''},
      {'id':'tissue','title':'Conductivity calibration and 3D tissue activation','scale':'tissue','inputs':{},'expected':{},
       'prompt':COMMON+'''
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
'''},
      {'id':'organ','title':'Paced-cell initialization of prepared ventricular anatomy','scale':'organ',
       'inputs':{'heart.'+k:v for k,v in inputs.items()},'expected':{},'organ_duration_ms':organ_duration_ms,
       'prompt':COMMON+'''
Question: Can a compatible paced-cell state be transferred into this prepared ventricular mesh,
and what activation and voltage evolution are actually recorded in its pacing window?
The provided inputs/heart.pts,.elem,.lon are prepared biventricular anatomy with coordinates um.
1. Run cell-pacing -> original/cell: model=DrouhardRoberge,bcl_ms=500,duration_ms=1000.
   Analyze Vm -> analysis/cell.json and plot -> figures/cell. Locate its actual final .sv file;
   inspect its model with AutoCARP-compatible state parsing; never use a state of another model.
2. Run organ-pacing -> original/heart: model=DrouhardRoberge, mesh_prefix=ABSOLUTE/inputs/heart,
   initial_state=the new cell .sv, coordinate_unit=um,duration_ms=ORGAN_DURATION,dt_us=100,
   field_interval_ms=5,conductivity_S_per_m=0.2,stimulus_depth_mm=6. The API retains its
   pinned strength100,duration2ms stimulus. Do not change these or run a substitute.
3. Measure mesh-info -> analysis/geometry.json; igb-info -> analysis/heart-info.json;
   activation0mV -> analysis/activation.json with the full node array as a separate artifact.
   Plot-activation -> figures/activation and animate actual fields -> figures/propagation
   (fps=ORGAN_FPS,frame_stride=1). Use input mesh points and explicit coordinate_unit=um.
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
placeholder fibers and the finite ORGAN_DURATION ms observation window. Report the observed fraction
activated and any remaining unactivated nodes; do not assume complete activation. No physiological
or clinical validation claim. Cell trace, activation PNG and GIF poster provide at least three PNG figures.
'''.replace('ORGAN_DURATION',str(organ_duration_ms)).replace('ORGAN_FPS','2' if organ_duration_ms==30 else '10')+('\nFor this longer run set timeout_s=600 (CLI --timeout 600) for BOTH organ-pacing and replay_study. The outer study budget is 1200 seconds.\n' if organ_duration_ms>30 else '')}]
