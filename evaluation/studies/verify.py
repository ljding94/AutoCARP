"""Independent checks for CA-14 demonstrations, separate from agent interpretation."""
import hashlib
import json
import math
from pathlib import Path

from evaluation.ca09 import oracle as o


def hashes(root):
    return {str(p.relative_to(root)):o.sha(p) for p in sorted(Path(root).rglob('*')) if p.is_file()}


def load(path):
    def invalid(value): raise ValueError('Nonfinite JSON constant: '+value)
    return json.loads(Path(path).read_text(),parse_constant=invalid)


def _same(actual, expected, path='', tolerance=.001):
    if isinstance(expected,dict):
        return isinstance(actual,dict) and all(k in actual and _same(actual[k],v,path+'/'+k,tolerance) for k,v in expected.items())
    return o.close(actual,expected,.11 if 'apd' in path else .0002 if 'speed_m_per_s' in path else tolerance)


def verify(task, workspace, references):
    ws=Path(workspace);checks={};details={};tid=task['id'];raw={}
    organ_duration=task.get('organ_duration_ms',30)
    def check(name, fn):
        try:
            result=fn();checks[name]=bool(result)
        except Exception as error:
            checks[name]=False;details[name]={'error':type(error).__name__,'message':str(error)[:1200]}
    def manifest(name, study, params):
        saved=load(ws/'original'/name/'study.json')
        return saved['study_id']==study and saved['execution_status']=='succeeded' and all(saved['parameters'].get(k)==v for k,v in params.items())
    def cell():
        header=o.find_header(ws/'original/pacing');m=o.cell(header,400);c=o.calcium(header,400)
        rest=next((ws/'original/restitution').rglob('*_APD_restitution.dat'))
        raw.update(pacing={'complete_beats':m['complete_beats'],'last_apd90_ms':m['last_apd90_ms'],'last_peak_vm_mv':m['last_peak_vm_mv'],'last_peak_cai_um':c['last_peak_cai_um']},restitution=o.restitution(rest))
        return True
    def tissue():
        import numpy as np
        row=np.loadtxt(next((ws/'original/calibration').rglob('results.dat')),ndmin=2)[-1]
        vm=o.find_vm(ws/'original/slab');info,t,values=o.igb(vm);act=o.activation(vm)
        raw.update(calibration={'speed_m_per_s':float(row[0]),'intracellular_conductivity_S_per_m':float(row[1]),'extracellular_conductivity_S_per_m':float(row[2])},slab={'nodes':int(values.shape[1]),'frames':int(values.shape[0]),'time_end_ms':float(t[-1]),'last_activation_ms':act['last_activation_ms']})
        # The separate slab keeps its pinned defaults; calibration is not applied to it.
        resolved=next((ws/'original/slab').rglob('parameters.par')).read_text()
        import re
        return bool(re.search(r'(?m)^\s*mass_lumping\s*=\s*0\b',resolved))
    def organ():
        import numpy as np
        vm=o.find_vm(ws/'original/heart');info,t,values=o.igb(vm)
        candidates=[p for p in (ws/'original/cell').rglob('*.sv') if 'DrouhardRoberge' in p.read_text()]
        if len(candidates)!=1:raise ValueError('Need one newly generated compatible cell state')
        state=candidates[0];state_vm=float(state.read_text().splitlines()[0].split('#')[0])
        copied=ws/'original/heart/INIT.sv'
        loaded=any('read_sv(): Initialization using file:' in p.read_text(errors='replace') for p in (ws/'original/heart').rglob('*.log'))
        initial=float(values[0,0]);uniform=bool(np.all(np.abs(values[0]-state_vm)<.001))
        raw.update(state_transfer={'state_model':'DrouhardRoberge','state_loaded':loaded,'frame_zero_vm_mv':initial,'time_end_ms':float(t[-1]),'all_initial_nodes_match':uniform},activation=o.activation(vm))
        details['state_provenance']={'source':str(state.relative_to(ws)),'source_sha256':o.sha(state),'copied_sha256':o.sha(copied),'state_vm_mv':state_vm,'log_load_marker':loaded,'all_initial_nodes_match':uniform}
        saved=load(ws/'original/heart/study.json')
        field_clock = len(t)==organ_duration//5+1 and float(t[0])==0 and float(t[-1])==organ_duration and bool(np.all(np.diff(t)==5))
        protocol_hash = saved['protocol_source']['sha256']==o.sha(ws/'original/heart/organ.par')
        return (loaded and uniform and field_clock and protocol_hash and o.sha(state)==o.sha(copied)
                and Path(saved['initial_state_source']['path']).resolve()==state.resolve()
                and saved['initial_state_source']['sha256']==o.sha(state))

    if tid=='cell':
        check('pacing_protocol',lambda:manifest('pacing','cell-pacing',{'model':'tenTusscherPanfilov','bcl_ms':400,'duration_ms':1600}))
        check('restitution_protocol',lambda:manifest('restitution','apd-restitution',{'model':'tenTusscherPanfilov','bcl_ms':500,'prebeats':5,'nbeats':3,'ci_min_ms':300,'ci_max_ms':500,'ci_step_ms':100}))
        check('raw_measurements',cell);primary='pacing'
    elif tid=='tissue':
        check('calibration_protocol',lambda:manifest('calibration','conduction-velocity',{'model':'tenTusscherPanfilov','resolution_um':200,'velocity_m_per_s':.55,'converge':1}))
        check('slab_protocol',lambda:manifest('slab','niederer',{'dx_um':500,'dt_us':20,'duration_ms':60}))
        check('raw_measurements_and_slab_mass_lumping',tissue);primary='slab'
    else:
        check('cell_protocol',lambda:manifest('cell','cell-pacing',{'model':'DrouhardRoberge','bcl_ms':500,'duration_ms':1000}))
        check('organ_protocol',lambda:manifest('heart','organ-pacing',{'model':'DrouhardRoberge','coordinate_unit':'um','duration_ms':organ_duration,'dt_us':100,'field_interval_ms':5,'conductivity_S_per_m':.2,'stimulus_depth_mm':6}))
        check('raw_measurements_and_state_load',organ);primary='heart'
    def replay():
        before=load(ws/'snapshot.json');original=ws/'original';copy=ws/'replay'/primary
        ev=load(copy/'replay-evidence.json');a=original/primary
        if tid=='cell':
            original_files={p.name:o.sha(p) for p in a.rglob('*.bin')};replayed={p.name:o.sha(p) for p in copy.rglob('*.bin')}
        else:original_files={'vm.igb':o.sha(o.find_vm(a))};replayed={'vm.igb':o.sha(o.find_vm(copy))}
        preserved=bool(before) and before==hashes(original)
        equal=bool(original_files) and original_files==replayed
        raw['replay']={'original_preserved':preserved,'numerical_replay_equal':equal}
        raw_files=list(copy.rglob('*.bin')) if tid=='cell' else [o.find_vm(copy)]
        return preserved and equal and ev['original_preserved'] is True and ev['original_hashes_before']==ev['original_hashes_after'] and ev['original_hashes_after']==hashes(a) and (ws/'snapshot.json').stat().st_mtime_ns<=min(p.stat().st_mtime_ns for p in raw_files)
    check('independent_replay_and_preservation',replay)
    check('reported_measurements_match_raw',lambda:_same(load(ws/'analysis/summary.json'),raw) and bool(raw))
    expected=references.get(tid)
    if expected is None:
        checks['matching_independent_reference']=False;details['matching_independent_reference']={'error':'Matching pinned reference unavailable'}
    else:check('matching_independent_reference',lambda:_same(raw,expected))
    def plots():
        import numpy as np
        sidecars=list((ws/'figures').glob('*.json'))
        if len(sidecars)<3:return False
        for p in sidecars:
            side=load(p);source=Path(side['source']['path'])
            if not source.resolve().is_relative_to(ws.resolve()):return False
            if o.sha(source)!=side['source']['sha256']:return False
            data=np.genfromtxt(p.with_suffix('.csv'),delimiter=',',skip_header=1,ndmin=2)
            if 'operation' not in side:
                if source.suffix=='.igb':_,times,values=o.igb(source);values=values[:,side['node']]
                else:
                    from evaluation.visuals.prepare import bench
                    fields,_=bench(source);times=fields['t'];values=fields['Cai' if side['quantity_unit']=='uM' else 'Vm']
                if data.shape!=(len(times),2) or not np.allclose(data[:,0],times,atol=1e-8,rtol=0) or not np.allclose(data[:,1],values,atol=1e-6,rtol=0):return False
            elif side['operation']=='plot-restitution':
                r=o.restitution(source)
                if data.shape!=(len(r['di_ms']),2) or not np.allclose(data[:,0],r['di_ms'],rtol=0,atol=1e-8) or not np.allclose(data[:,1],r['apd90_ms'],rtol=0,atol=1e-8):return False
            elif side['operation']=='plot-cv':
                if 'history_source' in side:
                    history=Path(side['history_source']['path'])
                    if o.sha(history)!=side['history_source']['sha256']:return False
                    lines=[line.split() for line in history.read_text().splitlines() if line.strip()]
                    column=lines[0].index('CV');velocities=[float(row[column]) for row in lines[1:]]
                    if not np.array_equal(data[:,0],np.arange(len(velocities))) or not np.array_equal(data[:,1],velocities):return False
                else:
                    r=np.loadtxt(source,ndmin=2)
                    if not np.array_equal(data[:,0],np.arange(1,len(r)+1)) or not np.array_equal(data[:,1],r[:,0]):return False
            elif side['operation']=='animate':
                h,t,values=o.igb(source);indices=side['recorded_frame_indices']
                if side['recorded_times_ms']!=t[indices].tolist() or not np.array_equal(data[:,1],t[indices]):return False
            elif side['operation']=='plot-activation':
                r=o.activation(source);ids=data[:,0].astype(int);t0=r.get('activation_ms')
                # Oracle summary omits the vector; derive independently from sampled raw fields.
                h,t,v=o.igb(source);threshold=side['threshold_mv'];a=v[:-1,ids].astype(float);b=v[1:,ids].astype(float)
                crossing=(a<threshold)&(b>=threshold);any_cross=crossing.any(axis=0);first=crossing.argmax(axis=0)
                expected_times=np.full(len(ids),np.nan);j=np.flatnonzero(any_cross);i=first[j]
                expected_times[j]=t[i]+(threshold-a[i,j])*(t[i+1]-t[i])/(b[i,j]-a[i,j])
                if not np.allclose(data[:,-1],expected_times,equal_nan=True,atol=1e-6,rtol=0):return False
                geometry=Path(side['geometry']['path'])
                if o.sha(geometry)!=side['geometry']['sha256'] or side['coordinate_unit']!='um':return False
                points=np.loadtxt(geometry,skiprows=1)
                if not np.array_equal(ids,np.asarray(side['selected_node_ids'])) or not np.allclose(data[:,1:4],points[ids]/1000,atol=1e-9,rtol=0):return False
            for ext,meta in side['artifacts'].items():
                if o.sha(p.with_suffix('.'+ext))!=meta['sha256']:return False
        return True
    check('source_bound_figures_and_clocks',plots)
    def report():
        from pypdf import PdfReader
        report=ws/'report';spec=load(ws/'report-spec.json');saved=load(report/'report.json');prov=load(report/'provenance.json')
        if saved!=spec:return False
        if len(spec['claims'])<3 or len([a for a in spec['artifacts'] if a['role']=='figure'])<3:return False
        if prov.get('scientific_verification')!='not_performed':return False
        pdf=PdfReader(report/'report.pdf');text='\n'.join(page.extract_text() or '' for page in pdf.pages)
        details['report']={'pages':len(pdf.pages),'sha256':o.sha(report/'report.pdf'),'claims':len(spec['claims']),'figures':len([a for a in spec['artifacts'] if a['role']=='figure']),'agent_authored_spec_sha256':o.sha(ws/'report-spec.json')}
        return len(pdf.pages)>=2 and all(word.lower() in text.lower() for word in ('methods','results','limitations','conclusions')) and len(text)>1500
    check('agent_authored_report_contract',report)
    details['independent_measurements']=raw
    return {'study_id':tid,'passed':all(checks.values()),'checks':checks,**details,
            'scope':'development_nonbenchmark; separate from CA-12 efficacy results',
            'human_review':'pending'}
