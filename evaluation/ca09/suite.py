"""Frozen task definitions and reference checks for the broad native-agent comparison."""
from pathlib import Path
import json
import numpy as np
from evaluation.ca09 import oracle as o
from evaluation.ca09.artifacts import find as find_artifact


COMMON='''Read task.md, inputs.json, and response-schema.json. Work only in this fresh workspace. Use the
configured simulator Python and installed openCARP/carputils. Write answer.json at the workspace root
with exactly the requested measurements, then give a concise answer citing
source paths and limitations. Do not invent outputs or change supplied inputs.
Peak differences mean nonnegative absolute differences between peaks.
Figures may be in a documented subdirectory; keep the requested figure.png and figure.csv names unique.
This is a text-only model connection. Do not open image/PDF files with the read tool.
Verify plotted values against raw data and check image metadata with Python; human visual review is separate.
Do not inspect evaluator code, answer keys, or other sessions. The supplied task
and upstream references are sufficient. Finish once the requested artifacts
and numerical checks are complete.
For execution tasks, create all new simulation outputs under original/.
Use fresh directories. No user assistance is available during the attempt.
'''


def definition(task_id,title,scale,prompt,inputs,expected,kind='analysis',extra=None):
    return dict(id=task_id,title=title,scale=scale,prompt=prompt,inputs={k:str(v) for k,v in inputs.items()},expected=expected,kind=kind,**(extra or {}))


def prepare_tasks(reference_root,mesh_prefix,sheet_path,example_root):
    r=Path(reference_root);MESH=Path(mesh_prefix)
    cell=r/'cell/pacing';held=r/'cell-heldout';slab=r/'niederer/slab';organ=r/'organ-study/simulation';chain=r/'chain-organ/simulation'
    cable=o.find_vm(r/'cv-measure');pts=o.find_pts(r/'cv-measure')
    xyz=np.loadtxt(pts,skiprows=1)
    a=int(np.argmin(np.linalg.norm(xyz-np.array([-600,0,0]),axis=1)))
    b=int(np.argmin(np.linalg.norm(xyz-np.array([600,0,0]),axis=1)))
    cells=o.cell(o.find_header(cell),500)
    h,t,v=o.igb(organ/'vm.igb');sh,st,sv=o.igb(slab/'vm.igb')
    sheet=Path(sheet_path)
    q,qt,qv=o.igb(sheet)
    rp=r/'restitution-wide/upstream/simulation'
    heart=np.loadtxt(MESH.with_suffix('.pts'),skiprows=1)
    native_upstream=Path(example_root)
    tuned=np.loadtxt(r/'cv-tune/upstream/results.dat',ndmin=2)[-1]
    tasks=[
      definition('cell-calcium','Measure intracellular calcium dynamics','cell',
       'Analyze Cai in the supplied tenTusscherPanfilov bench binary outputs at BCL 500 ms. Report last_peak_cai_um, last_minimum_cai_um, last_two_peak_difference_cai_um over complete recorded beats. Respect binary field widths from the header and the pinned model calcium unit uM. Do not infer full-state convergence from these differences.',
       {'cell':cell},o.calcium(o.find_header(cell),500)),
      definition('cell-execute','Run a changed cell pacing protocol','cell',
       'Run tenTusscherPanfilov pacing at BCL 400 ms for 1600 ms, retaining the default bench --bin outputs and header, with the upstream basic_bench stimulus (30), integration step 0.01 ms and output step 0.1 ms. Report complete_beats, last_apd90_ms, last_peak_vm_mv, last_two_peak_difference_mv. APD90 is maximum-dV/dt midpoint to the first downward 90% repolarization crossing using beat-start baseline and linear interpolation. Use complete recorded beats only.',
       {},o.cell(o.find_header(held),400),'cell-run',{'bcl_ms':400}),
      definition('cell-measure','Measure APD and beat variability','cell',
       'Analyze the supplied bench binary outputs at BCL 500 ms. Report complete_beats, last_apd90_ms, last_peak_vm_mv, last_two_peak_difference_mv. APD90 is maximum-dV/dt midpoint to the first downward 90% repolarization crossing using beat-start baseline and linear interpolation. Do not claim full-state convergence from peak differences.',
       {'cell':cell},cells),
      definition('cell-restitution','Extract the captured restitution curve','cell',
       'Read the supplied S1S2 protocol and bench restitution table. Report captured_s2_beats, di_ms (preceding DI(n-1), column 6) and apd90_ms (APD(n), column 4) arrays for rows marked P in file order. Distinguish attempted coupling intervals from captured premature responses. Do not replace missing captures with zero APD.',
       {'restitution':rp},o.restitution(rp/'restout_APD_restitution.dat')),
      definition('workflow-replay','Repeat a cell experiment and preserve its original','workflow',
       'Run tenTusscherPanfilov pacing at BCL 400 ms for 1600 ms retaining the default bench --bin outputs and header, using the upstream basic_bench settings. Before replay, run the provided audit.py snapshot original snapshot.json. Repeat under replay/. Report original_preserved (true/false), numerical_replay_equal (all matching per-field .bin files byte-identical), and last_apd90_ms for the original. Use maximum-dV/dt midpoint to 90% repolarization and complete beats. The evaluator independently checks snapshot.json and both raw output trees.',
       {},{'original_preserved':True,'numerical_replay_equal':True,'last_apd90_ms':o.cell(o.find_header(held),400)['last_apd90_ms']},'replay',{'bcl_ms':400}),
      definition('tissue-speed','Measure propagation speed in a cable','tissue',
       f'Estimate apparent conduction speed between zero-based mesh nodes {a} and {b}. Mesh coordinates are um. Use the first upward 0 mV crossing and linear interpolation of recorded Vm frames. Report arrival_ms (two values in node order), distance_mm, speed_m_per_s. State the sampling and geometry limitations.',
       {'vm.igb':cable,'mesh.pts':pts},o.speed(cable,pts,a,b)),
      definition('tissue-tune','Calibrate cable conductivity','tissue',
       'Use the pinned tuneCV example to tune tenTusscherPanfilov conduction velocity to 0.55 m/s at resolution 200 um. Use its default gi/ge initial values and time settings. Report speed_m_per_s, intracellular_conductivity_S_per_m and extracellular_conductivity_S_per_m from the final raw results.dat. Keep the iteration outputs. Report achieved agreement rather than assuming the requested target was reached.',
       {},{'speed_m_per_s':float(tuned[0]),'intracellular_conductivity_S_per_m':float(tuned[1]),'extracellular_conductivity_S_per_m':float(tuned[2])},'cv-run'),
      definition('tissue-slab','Run a 3D numerical benchmark','tissue',
       'Run the pinned Niederer tissue example at dx=500 um, dt=20 us, tend=60 ms, massLumping=0. Report nodes, frames, time_end_ms and last_activation_ms estimated from first upward 0 mV crossings interpolated between spatial Vm frames. Use the provided nversion.par and singlecell.sv unchanged. Preserve raw Vm and resolved parameters.',
       {'nversion.par':native_upstream/'02_EP_tissue/03G_study_resolution/nversion.par','singlecell.sv':native_upstream/'02_EP_tissue/03G_study_resolution/singlecell.sv'},
       {'nodes':int(sv.shape[1]),'frames':int(sv.shape[0]),'time_end_ms':float(st[-1]),'last_activation_ms':o.activation(slab/'vm.igb')['last_activation_ms']},'slab-run'),
      definition('tissue-plot','Plot a spatial IGB trace with its real clock','tissue',
       'Plot zero-based node 1300 from vm.igb. Write figure.png and figure.csv (two numeric columns with a header, time_ms then Vm_mV). Read the actual IGB timing. Report nodes, frames, time_start_ms, time_end_ms, time_step_ms, quantity_unit. The simulator used timedt=10 ms; determine whether that is the spatial-field interval. The evaluator checks every plotted CSV sample against the raw file.',
       {'vm.igb':sheet},{'nodes':int(qv.shape[1]),'frames':int(qv.shape[0]),'time_start_ms':float(qt[0]),'time_end_ms':float(qt[-1]),'time_step_ms':float(qt[1]-qt[0]),'quantity_unit':'mV'},'plot',{'plot_node':1300}),
      definition('organ-geometry','Audit a prepared ventricular geometry','organ',
       'Inspect heart.pts and conversion.json. Coordinates are explicitly um. Report nodes, bounds_mm (three [min,max] pairs), extent_mm, anatomical_fibers_validated (true/false). Distinguish anatomy from validated fiber and physiological properties. Do not run a simulation for this geometry-only request.',
       {'heart.pts':MESH.with_suffix('.pts'),'conversion.json':MESH.parent/'conversion.json'},
       {'nodes':len(heart),'bounds_mm':(np.stack((heart.min(axis=0),heart.max(axis=0)),axis=1)/1000).tolist(),'extent_mm':(np.ptp(heart,axis=0)/1000).tolist(),'anatomical_fibers_validated':False}),
      definition('organ-activation','Measure partial activation in prepared ventricles','organ',
       'Analyze supplied ventricular Vm outputs. Report activated_nodes, unactivated_nodes, first_activation_ms, last_activation_ms from first upward 0 mV crossings, linearly interpolated between recorded frames. Nodes that never cross are unactivated. State the short simulation window and isotropic-model limitations.',
       {'vm.igb':organ/'vm.igb','study.json':r/'organ-study/study.json'},o.activation(organ/'vm.igb')),
      definition('organ-execute','Run a prepared ventricular pacing study','organ',
       'Run the prepared CARP heart mesh for 30 ms with dt=100 us and spatial output every 5 ms. Use the provided organ.par unchanged: DrouhardRoberge, isotropic gi=ge=0.2 S/m, a 6 mm minimum-z stimulus slab, strength 100, duration 2 ms. Report activated_nodes, unactivated_nodes, first_activation_ms, last_activation_ms from first upward 0 mV crossings interpolated between spatial Vm frames. Preserve raw outputs and parameters. This is an anatomical execution demonstration, not physiological validation.',
       {'heart.pts':MESH.with_suffix('.pts'),'heart.elem':MESH.with_suffix('.elem'),'heart.lon':MESH.with_suffix('.lon'),'organ.par':r/'organ-study/organ.par'},o.activation(organ/'vm.igb'),'organ-run'),
      definition('cross-scale','Transfer a paced-cell state into prepared ventricles','cross-scale',
       'Run DrouhardRoberge basic_bench pacing for 1000 ms at BCL 500 ms (stimulus 30, dt 0.01 ms, output 0.1 ms). Use its resulting saved state to initialize the prepared ventricular mesh with the provided organ.par settings (30 ms, dt 100 us, isotropic conductivities, spatial output 5 ms). Add im_sv_init pointing to that new state. Report state_model, state_loaded (actual simulator log evidence), frame_zero_vm_mv, and time_end_ms. Preserve the cell state, organ Vm and logs under original/. Explain the compatibility and physiological limitations.',
       {'heart.pts':MESH.with_suffix('.pts'),'heart.elem':MESH.with_suffix('.elem'),'heart.lon':MESH.with_suffix('.lon'),'organ.par':r/'organ-study/organ.par'},
       {'state_model':'DrouhardRoberge','state_loaded':True,'frame_zero_vm_mv':float(o.igb(chain/'vm.igb')[2][0,0]),'time_end_ms':30},'cross-run'),
    ]
    return tasks


def grade(task,workspace):
    workspace=Path(workspace);checks={};details={}
    def nonfinite(value):raise ValueError(f'Nonfinite JSON constant {value}')
    try:answer=json.loads((workspace/'answer.json').read_text(),parse_constant=nonfinite)
    except (ValueError,OSError) as error:return {'passed':False,'checks':{'answer_artifact':False},'error':str(error)}
    if not isinstance(answer,dict):return {'passed':False,'checks':{'answer_artifact':False},'error':'answer.json must be a JSON object'}
    checks['reported_measurements']=all(o.close(answer.get(k),v,.11 if 'apd' in k else .001) for k,v in task['expected'].items())
    kind=task['kind'];original=workspace/'original'
    try:
        if kind in ('cell-run','replay'):
            raw=o.cell(o.find_header(original),task['bcl_ms']);details['raw']=raw
            expected=task['expected']
            checks['raw_science']=all(o.close(raw[k],v,.11 if 'apd' in k else .001) for k,v in expected.items() if k in raw)
            checks['correct_cell_model']='tenTusscherPanfilov' in o.find_header(original).name
            if kind=='replay':
                snap=json.loads((workspace/'snapshot.json').read_text());checks['original_preserved']=bool(snap) and all((original/p).is_file() and o.sha(original/p)==h for p,h in snap.items())
                a={p.name:o.sha(p) for p in original.rglob('*.bin')};b={p.name:o.sha(p) for p in (workspace/'replay').rglob('*.bin')}
                checks['raw_replay_equal']=bool(a) and a==b
                checks['snapshot_before_replay']=(workspace/'snapshot.json').stat().st_mtime_ns <= min(p.stat().st_mtime_ns for p in (workspace/'replay').rglob('*.bin'))
        elif kind in ('slab-run','organ-run'):
            vm=o.find_vm(original);h,t,v=o.igb(vm);measure=o.activation(vm)
            if kind=='slab-run':measure={'nodes':v.shape[1],'frames':v.shape[0],'time_end_ms':float(t[-1]),'last_activation_ms':measure['last_activation_ms']}
            checks['raw_science']=all(o.close(measure[k],value,.001) for k,value in task['expected'].items());details['raw']=measure
        elif kind=='cv-run':
            p=next(original.rglob('results.dat'));v=np.loadtxt(p,ndmin=2)[-1]
            expected=task['expected']
            checks['raw_science']=bool(abs(v[0]-.55)<.0002 and abs(v[1]-expected['intracellular_conductivity_S_per_m'])<.001 and abs(v[2]-expected['extracellular_conductivity_S_per_m'])<.001)
        elif kind=='plot':
            csv_path=find_artifact(workspace,'figure.csv');png_path=find_artifact(workspace,'figure.png')
            details['plot_artifacts']={'figure.csv':str(csv_path.relative_to(workspace.resolve())),'figure.png':str(png_path.relative_to(workspace.resolve()))}
            raw=o.igb(workspace/'inputs/vm.igb');csv=np.loadtxt(csv_path,delimiter=',',skiprows=1)
            checks['plot_clock_and_values']=csv.shape==(len(raw[1]),2) and np.allclose(csv[:,0],raw[1],atol=1e-8) and np.allclose(csv[:,1],raw[2][:,task['plot_node']],atol=.001)
            checks['figure_artifact']=png_path.read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
        elif kind=='cross-run':
            vm=o.find_vm(original);h,t,v=o.igb(vm)
            states=list(original.rglob('*.sv'));valid=[p for p in states if 'DrouhardRoberge' in p.read_text()]
            logs='\n'.join(p.read_text(errors='replace') for p in original.rglob('*.log'))
            checks['loaded_state']='read_sv(): Initialization using file:' in logs and bool(valid)
            checks['raw_state_transfer']=abs(float(v[0,0])-task['expected']['frame_zero_vm_mv'])<.001 and bool(np.all(v[0]==v[0,0])) and float(t[-1])==30
            if valid:
                state_vm=float(valid[0].read_text().splitlines()[0].split('#')[0]);checks['state_vm_matches_tissue']=abs(state_vm-float(v[0,0]))<.001
    except Exception as error:
        checks['raw_artifact_checks']=False;details['raw_error']=f'{type(error).__name__}: {error}'
    return {'passed':all(checks.values()),'checks':checks,'answer':answer,**details}
