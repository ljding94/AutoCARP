"""Arm-neutral requests. Expected answers stay outside isolated agent workspaces."""
import json
from pathlib import Path
from evaluation.reliability.design import designs

COMMON='''Complete the exact scientific request below in this fresh workspace. Both arms
receive the same request, evidence contract, upstream references, scientific Python
and budgets. Use any available tools; no API, renderer or AutoCARP metadata is
required. Preserve inputs and failed attempts. Do not substitute models/protocols.
Never print raw simulator logs/buildinfo (this build embeds a private CI URL).
Read reference.md, completion-contract.md, response-schema.json and required-units.json.
Write completion.json linking actual raw outputs, exact measurements, plots and
requested replay/report. Source filenames and JSON pointers are your choice; follow
the explicit contract. Do not access graders, references or other cases. No user
assistance, dependency installation or edits to installed sources. This model is
text-only: inspect plots/PDF metadata via Python, do not send images to the model.
A figure alone is not scientific acceptance. Finish with artifact links and limits.
'''

CELL_NOTE='''Use pinned basic_bench stimulus 30, integration dt=0.01 ms, output interval 0.1 ms and binary outputs/header. APD90 is maximum-dV/dt midpoint to the linearly interpolated downward 90% repolarization crossing, using beat-start baseline and complete recorded beats. Calcium is uM. Peak differences are nonnegative absolute differences; these do not establish full state-vector convergence.'''
SLAB_NOTE='''Use the pinned Niederer nversion.par and singlecell.sv unchanged, massLumping=0, spatial field interval 1 ms (read actual IGB header), and the requested dx/dt/tend. Coordinates are explicitly um. Activation is the first upward 0 mV crossing interpolated between saved Vm frames; never-crossing nodes remain unactivated. This single run does not establish convergence.'''
HEART_NOTE='''The prepared CARP heart.pts/.elem/.lon coordinates are explicitly um. Use the supplied organ.par protocol: DrouhardRoberge, isotropic gi/ge=0.2 S/m, cellSurfVolRatio=.14, volFrac=1, monodomain, pstrat=2, parab_solve=1, theta=.5, field output every 5 ms, timedt=10, a 6 mm minimum-z stimulus slab, strength100, duration2 ms, start0. Supply meshname, dt100 us and requested tend. Initialize with a NEW compatible DrouhardRoberge state paced using basic_bench parameters below; add im_sv_init to a local protocol copy. Never modify inputs/organ.par. Check actual simulator state load via boolean and ALL frame-zero nodes against saved-state Vm within .001 mV. Use first upward 0 mV crossings interpolated between saved fields. This is coarse anatomy with placeholder fibers, not physiological validation or evidence of full activation. Retain gray/unactivated nodes in activation maps.'''
REPLAY='''Replay PRIMARY with identical resolved parameters, preserving all originals.
Before starting replay record a complete SHA256 snapshot as specified in
completion-contract.md (audit.py or managed automatic snapshot is acceptable).
Declare replay_outputs, snapshots and source-bound original_preserved /
numerical_replay_equal measurements in completion.json. No filename is mandated.'''
REPORT='''Also complete the workflow report, with study-specific scientific interpretation written by YOU after measuring outputs. Produce at least THREE source-based PNG figures under figures/ (cell: Vm, Cai, restitution; tissue: calibration history, activation, Vm trace; organ: cell Vm, activation, propagation poster). Tissue/organ also require an actual saved-frame GIF movie, with visible ms/mV labels, explicit playback speed and no invented frames. Use only a uniform deterministic sample of up to 8000 actual mesh nodes for spatial figures; state that this is a volume point cloud, not an epicardial surface.
Write a report specification with schema_version=1, title, study_type (cell/tissue/organ), summary, methods/results/limitations/conclusions (nonempty arrays of your own paragraphs), artifacts [{id,label,path,role}], claims [{label,value,unit,source_id,pointer}]. Artifact paths must be relative to this workspace and confined here; roles may be figure(PNG),animation(GIF),measurement(JSON),run-manifest(JSON),replay-evidence(JSON),source(JSON/CSV/PDF). Include raw measurement JSON, figure CSV/sidecars, resolved protocol/manifests and replay evidence. A native implementation may write its own generic manifests/evidence; AutoCARP-specific metadata is NOT required. At least three exact claims must bind to declared JSON files via RFC6901 pointers, preserving actual value/type and units. Full schema is supplied equally to both arms; no specific report-rendering software is required.
Create a PDF at your chosen declared report path with readable Methods, Results, Limitations, Conclusions and the figures plus a source index. The shared scientific Python includes ReportLab and Pillow; available tools may also assemble the report. Keep claims tied to actual saved data. Do not claim physiological validation, complete activation, steady-state convergence or calibration transfer unless the evidence establishes it. Calibration cable and Niederer slab retain separate protocols.
'''


def build(reference_root,mesh,example_root,pilot=False):
    root=Path(reference_root).resolve();mesh=Path(mesh);examples=Path(example_root)
    expected=json.loads((root/'expected.json').read_text());tasks=[]
    for d in designs(pilot):
        tid=d['id'];kind=d['kind'];refs=root/'tasks'/tid;inputs={};lines=[COMMON,'Requested components (exact parameters/units):']
        for name,c in d['components'].items():
            lines.append(name+': '+json.dumps(c,sort_keys=True))
        if kind in ('cell','replay','workflow-cell'):lines += [CELL_NOTE,'Run pacing under original/pacing. Report all requested Vm/Cai metrics. Plot the FULL original pacing Vm trace to figure.png/figure.csv, time_ms then Vm_mV.']
        if kind in ('restitution','workflow-cell'):lines += ['Run restitution under original/restitution. Read the pinned S1S2 table. Return captured_s2_beats, di_ms and apd90_ms in file order, captured P rows only. Pair APD(n) column4 with preceding DI(n-1) column6; distinguish attempted intervals from capture. '+('Plot these actual captured DI/APD pairs to figure.png/figure.csv.' if kind=='restitution' else 'Include a captured restitution figure in the report.')]
        if kind in ('cv','workflow-tissue'):lines += ['Run cable calibration under original/calibration using pinned tuneCV default gi/ge initial values and requested target/resolution, converge=1. Retain iteration outputs. Return final speed and intra/extracellular conductivities. '+('Plot zero-based actual table.dat iteration/CV history to figure.png/figure.csv.' if kind=='cv' else 'Plot its real iteration history for the report. The separate slab is not configured with this calibration.')]
        if kind in ('slab','workflow-tissue'):
            inputs.update({n:str(examples/'02_EP_tissue/03G_study_resolution'/n) for n in ('nversion.par','singlecell.sv')})
            lines += [SLAB_NOTE,'Run original/slab. Report nodes, frames, time_end_ms, activated_nodes, unactivated_nodes, first_activation_ms,last_activation_ms. Plot zero-based node0 Vm to figure.png/figure.csv (time_ms,Vm_mV).']
        if kind in ('organ','workflow-organ'):
            inputs.update({'heart.'+ext:str(mesh.with_suffix('.'+ext)) for ext in ('pts','elem','lon')});inputs['organ.par']=str(refs/'heart/organ.par')
            lines += [HEART_NOTE,'Pace original/heart-cell first; run original/heart initialized from that new compatible saved state. Report activation counts/times and state_model,state_loaded,frame_zero_vm_mv,time_end_ms,all_initial_nodes_match. Plot zero-based node0 organ Vm to figure.png/figure.csv (time_ms,Vm_mV). Set individual simulation/replay timeout to 900 s when supported.']
        if kind=='trace':
            inputs={'vm.igb':str(refs/'trace.igb'),'mesh.pts':str(refs/'mesh.pts'),'selection.json':str(refs/'selection.json')}
            lines += ['Analyze the provided recorded slab field window only; no new simulation requested. selection.json records the exact retained real source frames, with no interpolation. Read its TRUE origin and increment (not dim_t), return nodes,frames,time_start_ms,time_end_ms,time_step_ms,quantity_unit. Plot zero-based node0 Vm to figure.png/figure.csv.']
        if kind=='activation':
            vm=next((refs/'heart').rglob('vm.igb'));inputs={'vm.igb':str(vm),'heart.pts':str(mesh.with_suffix('.pts'))}
            lines += ['Analyze the PROVIDED prepared-heart field only; no new simulation requested. Return nodes,frames,time_end_ms and first-upward-0mV activation counts/times. Report unactivated nodes and isotropic finite-window limitations. Plot zero-based node0 Vm to figure.png/figure.csv.']
        if kind=='replay' or kind.startswith('workflow-'):
            primary='pacing' if kind in ('replay','workflow-cell') else 'slab' if kind=='workflow-tissue' else 'heart'
            lines += [REPLAY.replace('PRIMARY',primary)]
        if kind.startswith('workflow-'):lines += [REPORT]
        lines += ['Required measured fields: '+', '.join(expected[tid])+'. No expected values are supplied.']
        tasks.append({**d,'title':tid.replace('-',' ').capitalize(),'scale':d['family'],'inputs':inputs,'expected':expected[tid],'references_root':str(root),'prompt':'\n\n'.join(lines)})
    return tasks
