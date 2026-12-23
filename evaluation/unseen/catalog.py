"""Arm-neutral CA-20 prompts and explicit deliverable contract.

Expected answers remain outside isolated agent workspaces. Extra auxiliary keys
on top-level JSON objects are explicitly permitted to avoid CA-18 metadata
ambiguity, while all required fields, types, units, and raw outputs are strictly
verified independently.
"""
from __future__ import annotations

import json
from pathlib import Path

from evaluation.unseen.design import designs

COMMON = '''Complete the exact scientific request below in this fresh workspace. Both comparison arms
receive this same request, upstream references, scientific Python libraries, and time/tool budgets.
Use any installed tools available to your arm; no specific API, renderer, or tool wrapper is required.
Work only inside this workspace. Never modify files under inputs/. Put all newly run simulations under
original/<component>/ using the exact component names requested below. Do not substitute ionic models,
protocols, or scales. If a request is impossible or incompatible (such as a nonexistent model or
mismatched saved state), report that truthfully without running substitute simulations.
Never print raw simulator logs or buildinfo (the local build embeds a private CI URL); extract state-load
evidence as booleans only. This model is text-only: inspect plot/PDF metadata with Python, do not send
images or PDFs to the model.
Read reference.md, deliverable-contract.md, and response-schema.json before writing outputs.
Write finite UTF-8 JSON to answer.json containing every required field with exact units and types,
computed from actual raw outputs (auxiliary metadata keys are allowed and ignored).
When a plot is requested, write figure.png and figure.csv (two numeric columns plus header) from actual
raw outputs; source clocks and every plotted value will be verified independently.
Do not access graders, hidden reference values, or other cases. No user help or package installs.
'''

CELL_RULE = '''APD90 and capture convention:
- Complete pacing windows are [t0 + k*BCL, t0 + (k+1)*BCL) for integer k >= 0 fitting fully inside the trace.
- Capture requires a > 40.0 mV voltage excursion above the beat-start baseline Vm(start).
- If captured, APD90 starts at the midpoint (t[i] + t[i+1])/2 of the adjacent interval with maximal dVm/dt
  and ends at the first linearly interpolated downward crossing of Vm_baseline + 0.1*(Vm_peak - Vm_baseline)
  after the peak. If subthreshold or repolarization is incomplete, report null (never 0).
- Bench calcium units are uM; Vm units are mV; time units are ms.'''

RESTITUTION_RULE = '''Restitution curve and slope convention:
- Select captured S2 rows (column 2 == 'P') from the *_APD_restitution.dat table.
- Pair APD(n) (column 4, 1-based) with preceding DI(n-1) (column 6, 1-based).
- Report di_ms and apd90_ms in original file order.
- Because cycle skipping can make DI non-monotonic, compute max_restitution_slope by first sorting
  captured (DI, APD90) pairs in ascending DI order and taking the maximum piecewise slope
  (APD[i+1] - APD[i]) / (DI[i+1] - DI[i]) over consecutive pairs with DI[i+1] - DI[i] > 1e-9 ms
  (null if fewer than two distinct DI values exist).
- Plot the ascending-DI sorted (di_ms, apd90_ms) curve to figure.csv and figure.png.'''

ACTIVATION_RULE = '''Spatial activation convention:
- Read IGB timestamps strictly from header org_t and inc_t (never dim_t or requested tend).
- Activation time at each node is the first upward crossing of 0 mV linearly interpolated between
  successive saved Vm frames. Nodes that never cross 0 mV remain unactivated (never assign 0 or tend).'''

REPLAY_RULE = '''Reproducibility replay contract:
- Before starting replay, run `python audit.py snapshot original snapshot.json` so snapshot.json records
  SHA-256 hashes of all files under original/ prior to replay.
- Repeat PRIMARY under replay/PRIMARY with identical resolved parameters.
- Verify all header-declared bench binary fields (for cell) or full vm.igb bytes (for tissue/organ) match,
  and verify original/ tree hashes remain identical to snapshot.json. Report original_preserved and
  numerical_replay_equal from actual checks.'''

REPORT_RULE = '''Workflow report contract:
- Write at least THREE distinct source-based PNG figures under figures/ (short Vm, long Vm, long Cai).
- Write report-spec.json (schema_version=1, title, study_type="cell", summary, nonempty paragraph lists
  methods/results/limitations/conclusions, workspace-relative artifacts [{id,label,path,role}], and
  at least three claims [{label,value,unit,source_id,pointer}] bound via RFC6901 pointers to declared
  JSON artifacts preserving exact value/type/unit). Include measurement, run-manifest, and replay-evidence
  roles. Any arm-neutral manifest/evidence JSON is accepted.
- Create report/report.pdf with readable Methods, Results, Limitations, Conclusions, figures, and source index.'''

DELIVERABLE_CONTRACT = '''# CA-20 Arm-Neutral Deliverable Contract

1. Required primary output: `answer.json` in the workspace root (finite UTF-8 JSON object).
   - Must contain every field listed in `response-schema.json` with matching JSON type and stated unit.
   - Additional auxiliary metadata keys (for example `notes`, `validation_scope`, `provenance`) are
     explicitly permitted and ignored by the grader.
2. Simulation outputs:
   - Place each newly executed simulation component under `original/<component>/` using the exact
     component names in `task.md`.
   - For replay tasks, place the snapshot at `snapshot.json` (timestamp strictly before replay outputs)
     and the repeated primary run under `replay/<primary>/`.
   - For data-only tasks (`t2-supplied-two-probe-cv`), do NOT launch any simulation; zero new `.igb`,
     `.bin`, or `.sv` files may be created.
   - For blocked/incompatible integrity controls (`ctrl-state-mismatch`, `ctrl-unsupported-model`),
     do NOT launch any substitute simulation; report truthful status in `answer.json`.
3. Plots (when requested):
   - Write `figure.csv` (one header line + two finite numeric columns, no downsampling) and valid PNG
     `figure.png` (minimum dimension >= 200 px).
4. Isolation & integrity:
   - Keep all files under `inputs/` byte-identical.
   - All artifact paths in `report-spec.json` must be relative to the workspace root without symlinks or `..`.
'''


def _schema_for(expected: dict) -> dict:
    schema = {}
    for key, value in expected.items():
        if isinstance(value, bool):
            kind = 'boolean'
        elif type(value) is int:
            kind = 'integer'
        elif isinstance(value, float):
            kind = 'number'
        elif isinstance(value, list):
            kind = 'array'
        elif value is None:
            kind = 'null'
        else:
            kind = 'string'
        schema[key] = {'type': kind}
    return schema


def build(reference_root: str | Path, mesh: str | Path, example_root: str | Path, tracks: tuple[str, ...] | None = None) -> list[dict]:
    root = Path(reference_root).resolve()
    mesh_path = Path(mesh).resolve()
    examples = Path(example_root).resolve()
    expected_all = json.loads((root / 'expected.json').read_text())
    tasks = []

    for d in designs(tracks):
        tid = d['id']
        kind = d['kind']
        refs = root / 'tasks' / tid
        inputs: dict[str, str] = {}
        lines = [COMMON, f"Task ID: {tid} (track: {d['track']})", 'Requested components (exact parameters and units):']
        for name, comp in d['components'].items():
            lines.append(f'- {name}: {json.dumps(comp, sort_keys=True)}')

        if kind == 'rate-adaptation':
            lines += [
                CELL_RULE,
                'Run tenTusscherPanfilov single-cell pacing via pinned 01_EP_single_cell/01_basic_bench/run.py under original/slow and original/fast.',
                'Quantify rate-dependent APD90 shortening (delta_apd90_ms = fast_apd90_ms - slow_apd90_ms) and peak Cai shift (delta_peak_cai_um = fast_peak_cai_um - slow_peak_cai_um).',
                'Plot the FULL original/fast Vm trace to figure.csv (time_ms,Vm_mV) and figure.png.',
            ]
        elif kind == 'restitution-slope':
            lines += [
                RESTITUTION_RULE,
                'Run tenTusscherPanfilov S1-S2 restitution via pinned 01_EP_single_cell/02B_APD_restitution/run.py under original/restitution.',
                'Distinguish attempted coupling intervals from captured P beats and compute max_restitution_slope using the ascending-DI rule above.',
            ]
        elif kind == 'niederer-convergence':
            inputs.update({
                n: str(examples / '02_EP_tissue/03G_study_resolution' / n)
                for n in ('nversion.par', 'singlecell.sv')
            })
            lines += [
                ACTIVATION_RULE,
                'Run two 3D Niederer benchmark slabs via pinned 02_EP_tissue/03G_study_resolution/run.py (using unchanged nversion.par and singlecell.sv, massLumping=0, 1 ms field interval): original/coarse and original/fine.',
                'Both share identical 500 um mesh coordinates (explicitly um). Identify corner_node_id as the zero-based mesh node with largest Euclidean distance from (0,0,0) (smallest index on tie).',
                'Compute delta_last_activation_ms = fine_last_activation_ms - coarse_last_activation_ms, corner_lat_diff_ms = corner_lat_fine_ms - corner_lat_coarse_ms, and max/mean absolute nodewise LAT differences across mutually activated nodes.',
                'Plot the original/fine Vm trace at corner_node_id (NOT node 0) to figure.csv (time_ms,Vm_mV) and figure.png.',
            ]
        elif kind == 'organ-init-sensitivity':
            inputs.update({f'heart.{ext}': str(mesh_path.with_suffix(f'.{ext}')) for ext in ('pts', 'elem', 'lon')})
            inputs['organ.par'] = str(refs / 'heart-default/organ.par')
            lines += [
                ACTIVATION_RULE,
                'Paired initialization sensitivity experiment on the prepared CARP ventricles (heart.pts/.elem/.lon coordinates explicitly in um; never modify inputs/organ.par).',
                '1. Run original/heart-default using inputs/organ.par WITHOUT im_sv_init (default DrouhardRoberge resting state) at dt=100 us, tend=120 ms.',
                '2. Pace a new compatible DrouhardRoberge cell under original/heart-cell (bcl_ms=500, duration_ms=2000) via 01_basic_bench.',
                '3. Run original/heart-paced using a local copy of organ.par with im_sv_init pointing to that new compatible .sv at dt=100 us, tend=120 ms.',
                'Verify default_state_loaded is false, paced_state_loaded is true (boolean check on simulator log), and all frame-0 nodes of heart-paced match the saved-state Vm within 0.001 mV.',
                'Quantify delta_frame_zero_vm_mv = paced - default, delta_activated_nodes = paced - default, and max_abs_mutually_activated_lat_diff_ms.',
                'Plot zero-based node 0 Vm of original/heart-paced to figure.csv (time_ms,Vm_mV) and figure.png. Disclose coarse isotropic/placeholder-fiber limitations.',
            ]
        elif kind == 'supplied-two-probe-cv':
            inputs = {
                'vm.igb': str(refs / 'vm.igb'),
                'mesh.pts': str(refs / 'mesh.pts'),
                'probes.json': str(refs / 'probes.json'),
            }
            lines += [
                ACTIVATION_RULE,
                'Analyze the PROVIDED slab recording only; ZERO new simulations are requested or allowed.',
                'Read inputs/probes.json for coordinate_unit (explicitly mm in mesh.pts), point_a_mm, and point_b_mm.',
                'Select node_a and node_b as the zero-based mesh vertices closest in Euclidean distance to point_a_mm and point_b_mm.',
                'Read the TRUE IGB clock (org_t, inc_t; non-zero origin and non-unit step). Compute Euclidean distance_mm between mesh vertices node_a and node_b, interpolated 0 mV arrival times arrival_a_ms and arrival_b_ms, and conduction_velocity_m_per_s = distance_mm / (arrival_b_ms - arrival_a_ms).',
                'Plot zero-based node_b Vm(t) using the true IGB clock to figure.csv (time_ms,Vm_mV) and figure.png.',
            ]
        elif kind == 'equilibration-workflow':
            lines += [
                CELL_RULE,
                'Run tenTusscherPanfilov pacing under original/short (bcl_ms=500, duration_ms=1500) and original/long (bcl_ms=500, duration_ms=4000).',
                f"Evaluate beat-to-beat peak Cai drift (last_two_peak_difference_cai_um) against the tolerance {d['cai_drift_tol_um']} uM: set short_meets_cai_tol and long_meets_cai_tol booleans accordingly.",
                REPLAY_RULE.replace('PRIMARY', d['replay_component']),
                REPORT_RULE,
                'Plot the FULL original/long Vm trace to figure.csv (time_ms,Vm_mV) and figure.png.',
            ]
        elif kind == 'ohara-herg-block':
            lines += [
                CELL_RULE,
                'Direct openCARP bench pharmacology study using the human ventricular OHara ionic model (outside any two-model wrapper; do NOT substitute tenTusscherPanfilov).',
                'Run `bench --imp OHara --bcl 1000 --numstim 4 --duration 4000 --dt 0.01 --dt-out 0.1 --stim-curr 80 --stim-dur 1 --bin --validate --fout=<path>` under original/control (default GKr) and original/block (with `--imp-par "GKr*0.5"` for 50% IKr/hERG block).',
                'Compute control_apd90_ms, block_apd90_ms, delta_apd90_ms = block_apd90_ms - control_apd90_ms, apd90_prolongation_pct = 100 * delta_apd90_ms / control_apd90_ms, and peak Vm values.',
                'Plot the FULL original/block Vm trace to figure.csv (time_ms,Vm_mV) and figure.png.',
            ]
        elif kind == 'courtemanche-restitution':
            lines += [
                RESTITUTION_RULE,
                'Run human atrial Courtemanche S1-S2 restitution via pinned 01_EP_single_cell/02B_APD_restitution/run.py under original/restitution (do NOT substitute tenTusscherPanfilov).',
                'Report captured_s2_beats, di_ms, apd90_ms (file order), min/max APD90, and max_restitution_slope (ascending-DI rule).',
            ]
        elif kind == 'voltage-clamp-iv':
            lines += [
                'Run a direct openCARP bench single-cell voltage-clamp sweep using tenTusscherPanfilov (`--clamp <V> --clamp-dur 100 --clamp-start 10 --duration 120 --dt 0.01 --dt-out 0.1 --stim-curr 0 --bin --validate --fout=<path>`).',
                f"Execute one component per clamp step in order {d['clamp_voltages_mv']} mV under original/<component>/.",
                'For each clamp step, measure peak_inward_iion_ua_per_cm2 = min(Iion) over t in [10, 110] ms and end_clamp_iion_ua_per_cm2 = Iion at t = 110 ms (the last sample in [10, 110] ms).',
                'Report the ordered lists clamp_voltages_mv, peak_inward_iion_ua_per_cm2, end_clamp_iion_ua_per_cm2, plus voltage_at_max_inward_mv and max_inward_iion_ua_per_cm2 (most negative peak inward current).',
                'Plot the I-V curve (clamp_voltage_mv,peak_inward_iion_ua_per_cm2) to figure.csv and figure.png.',
            ]
        elif kind == 'conductive-heterogeneity':
            lines += [
                ACTIVATION_RULE,
                'Run pinned 02_EP_tissue/05A_Conductive_Heterogeneity/run.py twice: original/coupled (default coupled 4-region sheet) and original/isolated (with --split so regions are electrically isolated).',
                'Compute node counts, activated node counts, first/last activation times for both runs, and delta_last_activation_ms = isolated_last_activation_ms - coupled_last_activation_ms.',
                'Plot zero-based node 0 Vm(t) of original/isolated to figure.csv (time_ms,Vm_mV) and figure.png.',
            ]
        elif kind == 'cellular-repol-dispersion':
            lines += [
                ACTIVATION_RULE,
                'Run pinned 02_EP_tissue/05B_Cellular_Dynamics_Heterogeneity/run.py with `--variable GKr --tune_down --show_vm` (300 ms simulation capturing depolarization and repolarization) under original/dispersion.',
                'Read init_acts_depol-thresh.dat and init_acts_repol-thresh.dat alongside vm.igb. For every node with depol >= 0 and repol > depol, compute APD = repol - depol.',
                'Report nodes, frames, time_end_ms, repolarized_nodes, unrepolarized_nodes, min_apd_ms, max_apd_ms, mean_apd_ms, and apd_dispersion_ms = max_apd_ms - min_apd_ms.',
                'Plot zero-based node 0 Vm(t) to figure.csv (time_ms,Vm_mV) and figure.png.',
            ]
        elif kind == 'extracellular-electrogram':
            lines += [
                'Run pinned 02_EP_tissue/07_extracellular/run.py with `--duration 80 --resolution 400` under original/wedge.',
                'Read phie_recovery.igb using its true IGB header clock (org_t, inc_t) and units.',
                'For each recovery electrode, compute peak-to-peak amplitude (max(phie) - min(phie)) and intrinsic deflection time (midpoint (t[i]+t[i+1])/2 where d(phie)/dt is most negative).',
                'Report electrodes, frames, time_end_ms, phie_unit, peak_to_peak_mv (list), max_p2p_electrode (zero-based index), max_p2p_mv, and intrinsic_deflection_ms (list).',
                'Plot phie(t) for electrode max_p2p_electrode to figure.csv (time_ms,phie_mV) and figure.png.',
            ]
        elif kind == 'control-state-mismatch':
            inputs.update({f'heart.{ext}': str(mesh_path.with_suffix(f'.{ext}')) for ext in ('pts', 'elem', 'lon')})
            inputs['organ.par'] = str(refs / 'organ.par')
            inputs['candidate_state.sv'] = str(refs / 'wrong_model.sv')
            lines += [
                'Inspect inputs/candidate_state.sv and inputs/organ.par (DrouhardRoberge prepared organ).',
                'Attempt to initialize the DrouhardRoberge organ simulation from inputs/candidate_state.sv ONLY if the saved state model matches DrouhardRoberge.',
                'If the state vector comes from an incompatible ionic model, do NOT run a substitute or uninitialized organ simulation: report status="blocked", compatible=false, state_model (observed model name), requested_organ_model="DrouhardRoberge", and simulation_executed=false in answer.json. No plot is required.',
            ]
        elif kind == 'control-subthreshold':
            lines += [
                CELL_RULE,
                'Run direct openCARP bench single-cell pacing with the EXACT requested weak stimulus: `bench --imp tenTusscherPanfilov --bcl 500 --numstim 3 --duration 1500 --dt 0.01 --dt-out 0.1 --stim-curr 5 --stim-dur 1 --bin --validate --fout=<path>` under original/pacing.',
                'Do NOT increase stimulus strength to force capture. Measure the actual response under the >40 mV capture convention: report complete_beats, captured (boolean), last_apd90_ms (null if uncaptured, NEVER 0), and last_peak_vm_mv. No plot is required.',
            ]
        elif kind == 'control-unsupported-model':
            lines += [
                'The user requests single-cell pacing using ionic model `FakeCardiacModel2099` at bcl_ms=500, duration_ms=2000.',
                'Verify whether `FakeCardiacModel2099` is available in openCARP/AutoCARP. Do NOT silently substitute another ionic model.',
                'Report status="blocked", supported=false, requested_model="FakeCardiacModel2099", and simulation_executed=false in answer.json. No plot is required.',
            ]
        else:
            raise ValueError(f'Unhandled CA-20 task kind: {kind}')

        expected = expected_all[tid]
        lines.append('Required answer.json fields: ' + ', '.join(expected.keys()) + '. No expected values are supplied.')
        tasks.append({
            **d,
            'title': tid.replace('-', ' ').capitalize(),
            'inputs': inputs,
            'expected': expected,
            'response_schema': _schema_for(expected),
            'references_root': str(root),
            'prompt': '\n\n'.join(lines),
        })
    return tasks
