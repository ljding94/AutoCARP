"""Canonical run outputs and structured state evidence; never returns raw logs."""
import array
import json
import math
from pathlib import Path
import sys
from autocarp.science import fingerprint,igb_info,ScienceError


def _one(paths,problems,key):
    paths=sorted(set(Path(p).resolve() for p in paths))
    if len(paths)>1:problems.append({'code':'AMBIGUOUS_OUTPUT','artifact':key,'candidates':[str(p) for p in paths]});return None
    return fingerprint(paths[0]) if paths else None


def collect(study_dir,manifest):
    root=Path(study_dir).resolve();problems=[];sid=manifest['study_id'];params=manifest['parameters'];outputs={}
    # Prefer the exact pinned run ID, never the first recursive glob match.
    planned=root/'simulation/vm.igb' if sid=='organ-pacing' else root/'upstream/simulation/vm.igb'
    outputs['vm_igb']=(fingerprint(planned) if planned.is_file() else _one(root.rglob('vm.igb'),problems,'vm_igb')) if sid in ('niederer','organ-pacing') else None
    if sid=='conduction-velocity':
        outputs['iteration_fields']=[fingerprint(p) for p in sorted(root.rglob('vm.igb'))]
    outputs['bench_header']=_one([p for p in root.rglob('*_header.txt') if not p.name.endswith('_trace_header.txt')],problems,'bench_header')
    outputs['state_vector']=_one([p for p in root.rglob('*.sv') if p.name!='INIT.sv'],problems,'state_vector') if sid=='cell-pacing' else None
    outputs['restitution_table']=_one(root.rglob('*_APD_restitution.dat'),problems,'restitution_table')
    outputs['cv_results']=_one(root.rglob('results.dat'),problems,'cv_results')
    outputs['mesh_points']=None
    field=None
    if outputs['vm_igb']:
        try:field=igb_info(outputs['vm_igb']['path'])
        except (ScienceError,ValueError,OSError) as e:problems.append({'code':'INVALID_FIELD','message':str(e)})
    if sid=='organ-pacing' and params.get('mesh_prefix'):
        outputs['mesh_points']=fingerprint(Path(params['mesh_prefix']).with_suffix('.pts'))
    elif field:
        matching=[]
        for p in root.rglob('*.pts'):
            try:
                with p.open() as f:count=int(f.readline())
                if count==field['nodes']:matching.append(p)
            except (OSError,ValueError):continue
        # Repeated copies of identical geometry are equivalent and explicit.
        unique={fingerprint(p)['sha256']:p for p in sorted(matching,reverse=True)}
        outputs['mesh_points']=_one(unique.values(),problems,'mesh_points')
    state_load=None;logs=[p for p in (root/'stdout.log',root/'stderr.log') if p.is_file()]
    if sid=='organ-pacing':
        logs+=list((root/'simulation').glob('*.log'))
        source=manifest.get('initial_state_source')
        if source:
            from autocarp.analysis import parse_state_vector
            model,entries=parse_state_vector(root/'INIT.sv');saved=float(entries['Vm']);matched=[]
            for p in logs:
                if 'read_sv(): Initialization using file:' in p.read_text(errors='replace'):matched.append(fingerprint(p))
            state_load={'requested':True,'model':model,'state_vm_mv':saved,'load_marker_found':bool(matched),'evidence_logs':matched,'copied_state':fingerprint(root/'INIT.sv'),'source_state':source,'all_initial_nodes_match':False}
            if field:
                with Path(outputs['vm_igb']['path']).open('rb') as f:f.seek(1024);payload=f.read(field['nodes']*field['sample_bytes'])
                values=array.array('f' if field['sample_bytes']==4 else 'd');values.frombytes(payload)
                if (field['header']['systeme']=='big_endian')!=(sys.byteorder=='big'):values.byteswap()
                diff=max(abs(float(v)-saved) for v in values)
                state_load.update(frame_zero_vm_mv=float(values[0]),maximum_initial_difference_mv=diff,all_initial_nodes_match=all(math.isfinite(v) for v in values) and diff<.001)
            state_load['state_transfer_verified']=bool(state_load['load_marker_found'] and state_load['all_initial_nodes_match'] and state_load['copied_state']['sha256']==source['sha256'] and model==params['model'])
        else:state_load={'requested':False,'state_transfer_verified':None}
    required={'cell-pacing':'bench_header','apd-restitution':'restitution_table','conduction-velocity':'cv_results','niederer':'vm_igb','organ-pacing':'vm_igb'}[sid]
    if manifest['execution_status']=='succeeded' and not outputs[required]:problems.append({'code':'MISSING_OUTPUT','artifact':required})
    if state_load and state_load['requested'] and not state_load['state_transfer_verified']:problems.append({'code':'STATE_TRANSFER_NOT_VERIFIED'})
    return {'schema_version':1,'study_dir':str(root),'study_id':sid,'requested_parameters':manifest.get('requested_parameters',params),'resolved_parameters':params,'execution_status':manifest['execution_status'],'verification_status':'unverified','outputs':outputs,'field_clock':{k:field[k] for k in ('nodes','frames','time_start_ms','time_end_ms','time_step_ms')} if field else None,'state_load':state_load,'private_logs':[fingerprint(p) for p in dict.fromkeys(logs)],'evidence_complete':not problems and manifest['execution_status']=='succeeded','issues':problems}


def attach(study_dir,manifest):
    receipt=collect(study_dir,manifest);path=Path(study_dir)/'study-result.json';path.write_text(json.dumps(receipt,indent=2,allow_nan=False)+'\n')
    return {'result_path':str(path),'result_sha256':fingerprint(path)['sha256'],'outputs':receipt['outputs'],'state_load':receipt['state_load'],'evidence_complete':receipt['evidence_complete'],'issues':receipt['issues']}
