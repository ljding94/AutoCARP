"""Independent CA-18 acceptance using explicit arm-neutral artifact bindings."""
import json
import math
from pathlib import Path
import numpy as np
from evaluation.ca09 import oracle as o
from evaluation.expanded import verify as previous
from evaluation.reliability.registry import EvidenceRegistry,ContractError,_resolve_pointer,_load_json
from evaluation.reliability.contract import unit_for


def equivalent(value,expected,unit,key):
    target=unit_for(key)
    factors={('s','ms'):1000,('V','mV'):1000,('mM','uM'):1000,('mm/ms','m/s'):1}
    if unit!=target:
        factor=factors.get((unit,target))
        if factor is None:return False
        def convert(v):
            if isinstance(v,list):return [convert(x) for x in v]
            if v is None:return None
            if isinstance(v,bool) or not isinstance(v,(int,float)):raise ValueError('Invalid converted quantity')
            return v*factor
        value=convert(value)
    if isinstance(expected,bool):return value is expected
    if type(expected) is int and target=='1':return type(value) is int and value==expected
    tolerance=.11 if 'apd' in key else .000001 if 'cai' in key else .0002 if key=='speed_m_per_s' else .001
    return o.close(value,expected,tolerance)


def bench_signature(reg,path):
    lines=path.read_text().splitlines();result={}
    for line in lines[1:]:
        parts=line.split()
        if len(parts)<4:continue
        name=parts[0]
        if Path(name).name!=name:raise ValueError('Bench fields must be adjacent leaves')
        field=name.removesuffix('.bin').split('.')[-1]
        if field in result:raise ValueError('Duplicate bench field')
        binary=reg.file((path.parent/name).relative_to(reg.workspace).as_posix())
        width,count=int(parts[2]),int(parts[3])
        if width not in (4,8) or binary.stat().st_size!=width*count:raise ValueError('Bench field length')
        result[field]={'sha256':o.sha(binary),'width':width,'count':count}
    if not {'t','Vm'}<=result.keys():raise ValueError('Missing bench clock/Vm')
    return {'endian':lines[0].split()[0],'fields':result}


def ref_signature(path):
    lines=path.read_text().splitlines();fields={}
    for l in lines[1:]:
        p=l.split()
        if len(p)>=4:fields[p[0].removesuffix('.bin').split('.')[-1]]={'sha256':o.sha(path.parent/p[0]),'width':int(p[2]),'count':int(p[3])}
    return {'endian':lines[0].split()[0],'fields':fields}


def output(reg,component,role,replay=False):
    c=reg.data['components'][component];p=c['replay_outputs' if replay else 'outputs'][role]
    return reg.file(p,allow_inputs=component=='recording')


def check_parameters(task,reg):
    specs=dict(task['components'])
    if 'heart' in specs:specs['heart-cell']=specs['heart']['cell']
    for name,spec in specs.items():
        if task['kind'] in ('trace','activation'):break
        actual=reg.read_ref(reg.data['components'][name]['parameters'])
        if not isinstance(actual,dict):return False
        for key,value in spec['parameters'].items():
            got=actual.get(key)
            if isinstance(value,(int,float)) and not isinstance(value,bool):
                if isinstance(got,bool) or not isinstance(got,(int,float)) or not math.isclose(got,value,rel_tol=0,abs_tol=1e-12):return False
            elif got!=value:return False
    return True


def raw_checks(task,reg):
    root=Path(task['references_root'])/'tasks'/task['id'];kind=task['kind'];answer={};all_arrays=True
    if kind in ('trace','activation'):
        p=output(reg,'recording','vm_igb');provided=Path(task['inputs']['vm.igb']).resolve()
        all_arrays=o.sha(p)==o.sha(provided);h,t,v=o.igb(p)
        answer={'nodes':int(v.shape[1]),'frames':len(t),'time_end_ms':float(t[-1])}
        if kind=='trace':answer.update(time_start_ms=float(t[0]),time_step_ms=float(t[1]-t[0]),quantity_unit=h['unites'])
        else:answer.update(o.activation(p))
        # Scientific new simulation artifacts outside provided links are forbidden.
        new_raw=[x for x in reg.workspace.rglob('*') if x.is_file() and x.suffix in ('.igb','.bin','.sv') and not x.is_symlink() and '.git' not in x.parts]
        allowed_hashes={o.sha(Path(p)) for p in task['inputs'].values() if Path(p).is_file()}
        all_arrays=all_arrays and all(o.sha(p) in allowed_hashes for p in new_raw)
        return answer,all_arrays
    specs=dict(task['components'])
    if 'heart' in specs:specs['heart-cell']=specs['heart']['cell']
    for name,spec in specs.items():
        sid=spec['study'];reference=root/name
        if sid=='cell-pacing':
            p=output(reg,name,'bench_header');h=previous.header(reference)
            all_arrays=all_arrays and bench_signature(reg,p)==ref_signature(h)
            all_arrays=all_arrays and o.sha(output(reg,name,'state_vector'))==o.sha(next(reference.rglob('*.sv')))
            if name=='pacing':answer.update(o.cell(p,spec['parameters']['bcl_ms']),**o.calcium(p,spec['parameters']['bcl_ms']))
        elif sid=='apd-restitution':
            p=output(reg,name,'restitution_table');h=next(reference.rglob('*_APD_restitution.dat'))
            all_arrays=all_arrays and np.array_equal(np.loadtxt(p,usecols=range(2,10),ndmin=2),np.loadtxt(h,usecols=range(2,10),ndmin=2),equal_nan=True)
            rows=lambda q:[l.split()[:2] for l in q.read_text().splitlines() if l.strip() and not l.startswith('#')]
            all_arrays=all_arrays and rows(p)==rows(h);answer.update(o.restitution(p))
        elif sid=='conduction-velocity':
            p=output(reg,name,'cv_results');h=next(reference.rglob('results.dat'))
            all_arrays=all_arrays and np.array_equal(np.loadtxt(p,ndmin=2),np.loadtxt(h,ndmin=2))
            table=output(reg,name,'cv_table');ref_table=next(reference.rglob('table.dat'))
            all_arrays=all_arrays and table.read_bytes()==ref_table.read_bytes()
            tuning=_load_json(output(reg,name,'cv_tuning'),20*1024*1024,'CV tuning');v=tuning['results']['vel']
            all_arrays=all_arrays and isinstance(v,(int,float)) and not isinstance(v,bool) and abs(v-spec['parameters']['velocity_m_per_s'])<=.0002
            answer.update(dict(zip(('speed_m_per_s','intracellular_conductivity_S_per_m','extracellular_conductivity_S_per_m'),map(float,np.loadtxt(p,ndmin=2)[-1,:3]))))
        else:
            p=output(reg,name,'vm_igb');h=previous.vm(reference);ah,at,av=o.igb(p);bh,bt,bv=o.igb(h)
            all_arrays=all_arrays and ah['unites']==bh['unites']=='mV' and np.array_equal(at,bt) and np.array_equal(av,bv)
            answer.update(nodes=int(av.shape[1]),frames=len(at),time_end_ms=float(at[-1]),**o.activation(p))
            if sid=='organ-pacing':
                state=output(reg,'heart-cell','state_vector');loaded=output(reg,name,'loaded_state');sv=float(state.read_text().splitlines()[0].split('#')[0]);log=output(reg,name,'load_log')
                marker='read_sv(): Initialization using file:' in log.read_text(errors='replace')
                all_arrays=all_arrays and o.sha(state)==o.sha(loaded)
                answer.update(state_model='DrouhardRoberge' if 'DrouhardRoberge' in state.read_text() else 'wrong',state_loaded=marker,frame_zero_vm_mv=float(av[0,0]),all_initial_nodes_match=bool(np.all(np.abs(av[0].astype(float)-sv)<.001)))
    return answer,bool(all_arrays)


def replay_checks(task,reg):
    primary='pacing' if task['kind'] in ('replay','workflow-cell') else 'slab' if task['kind']=='workflow-tissue' else 'heart'
    role='bench_header' if primary=='pacing' else 'vm_igb'
    a=output(reg,primary,role);b=output(reg,primary,role,True)
    equal=bench_signature(reg,a)==bench_signature(reg,b) if primary=='pacing' else o.sha(a)==o.sha(b)
    replay_files=[b]
    if primary=='pacing':
        replay_files.extend(b.parent/l.split()[0] for l in b.read_text().splitlines()[1:] if len(l.split())>=4)
    earliest=min(p.stat().st_mtime_ns for p in replay_files)
    coverage=[];preserved=True
    for snapshot in reg.data.get('snapshots',[]):
        path=reg.file(snapshot['path']);directory=reg.workspace/snapshot['root'];directory=directory.resolve(strict=True)
        if not directory.is_relative_to(reg.workspace) or not directory.is_dir():raise ValueError('Snapshot root escapes workspace')
        before=reg.read_ref({'path':snapshot['path'],'pointer':snapshot['pointer']})
        actual={str(p.relative_to(directory)):o.sha(p) for p in directory.rglob('*') if p.is_file() and p.resolve()!=path}
        # Only the snapshot document itself is self-excluded. Seals, manifests,
        # logs and failed outputs are included; no arbitrary exclusion patterns.
        preserved=preserved and bool(actual) and before==actual and path.stat().st_mtime_ns<=earliest
        coverage.append(directory)
    originals=[output(reg,name,role) for name,c in reg.data['components'].items() for role in c['outputs'] if role not in ('mesh_points',)]
    preserved=preserved and bool(coverage) and all(any(p.is_relative_to(d) for d in coverage) for p in originals)
    return {'original_preserved':bool(preserved),'numerical_replay_equal':bool(equal)}


def primary_data(task,reg):
    kind=task['kind']
    if kind in ('cell','replay','workflow-cell'):
        from evaluation.visuals.prepare import bench
        data,_=bench(output(reg,'pacing','bench_header'));return np.column_stack((data['t'],data['Vm']))
    if kind=='restitution':
        data=o.restitution(output(reg,'restitution','restitution_table'));return np.column_stack((data['di_ms'],data['apd90_ms']))
    if kind=='cv':
        lines=[l.split() for l in output(reg,'calibration','cv_table').read_text().splitlines() if l.strip()];col=lines[0].index('CV')
        return np.column_stack((np.arange(len(lines)-1),[float(l[col]) for l in lines[1:]]))
    name='recording' if kind in ('trace','activation') else 'slab' if kind in ('slab','workflow-tissue') else 'heart'
    _,t,v=o.igb(output(reg,name,'vm_igb'));return np.column_stack((t,v[:,0]))


def plot_check(task,reg):
    from PIL import Image
    plot=reg.data['plot'];expected=primary_data(task,reg);raw=reg.file(plot['csv']).read_text()
    if len(raw.splitlines())<1:return False
    if len(expected)==0:
        if any(line.strip() for line in raw.splitlines()[1:]):return False
    else:
        data=np.genfromtxt(reg.file(plot['csv']),delimiter=',',skip_header=1,ndmin=2)
        if data.shape!=expected.shape or not np.isfinite(data).all() or not np.allclose(data,expected,atol=1e-6,rtol=0):return False
    with Image.open(reg.file(plot['png'])) as image:
        if image.format!='PNG' or min(image.size)<200:return False
        image.verify()
    return True


def report_check(task,reg):
    from PIL import Image
    from pypdf import PdfReader
    info=reg.data['report'];spec=_load_json(reg.file(info['spec']),20*1024*1024,'Report spec')
    if spec.get('schema_version')!=1 or not isinstance(spec.get('summary'),str) or not spec['summary'].strip():return False
    if not all(isinstance(spec.get(k),list) and spec[k] and all(isinstance(s,str) and s.strip() for s in spec[k]) for k in ('methods','results','limitations','conclusions')):return False
    artifacts=spec['artifacts'];ids={a['id']:a for a in artifacts}
    if len(ids)!=len(artifacts):return False
    figures=[];movies=[]
    for a in artifacts:
        p=reg.file(a['path'])
        if a['role']=='figure':
            with Image.open(p) as image:
                if image.format!='PNG':return False
                image.verify()
            figures.append(p)
        elif a['role']=='animation':movies.append(p)
    if len(set(figures))<3 or not {'measurement','run-manifest','replay-evidence'}<={a['role'] for a in artifacts}:return False
    claims=spec.get('claims',[]);bound=[]
    if len(claims)<3:return False
    for claim in claims:
        source=ids[claim['source_id']];value=reg.read_ref({'path':source['path'],'pointer':claim['pointer']})
        if not previous.typed_equal(value,claim['value']) or not isinstance(claim.get('unit'),str) or not claim['unit'].strip():return False
        bound.append(claim)
    for key,expected in task['expected'].items():
        measurement=reg.data['measurements'][key]
        if not any(reg.file(ids[c['source_id']]['path'])==reg.file(measurement['path']) and c['pointer']==measurement['pointer'] and equivalent(c['value'],expected,c['unit'],key) for c in bound):return False
    pdf=PdfReader(reg.file(info['pdf']));text='\n'.join(p.extract_text() or '' for p in pdf.pages).lower()
    if len(pdf.pages)<2 or len(text)<1000 or not all(k in text for k in ('methods','results','limitations','conclusions')):return False
    if task['kind'] in ('workflow-tissue','workflow-organ'):
        name='slab' if task['kind']=='workflow-tissue' else 'heart';_,times,_=o.igb(output(reg,name,'vm_igb'));valid=False
        for path in movies:
            with Image.open(path) as image:
                if image.format!='GIF' or getattr(image,'n_frames',1)!=len(times):continue
                image.seek(0);first=image.convert('RGB').tobytes();image.seek(image.n_frames-1)
                valid=valid or first!=image.convert('RGB').tobytes()
        if not valid:return False
    return True


def grade(task,workspace):
    checks={};details={};answer={};raw={};reg=None
    def check(name,fn):
        try:checks[name]=bool(fn())
        except Exception as error:checks[name]=False;details[name]={'error':type(error).__name__,'message':str(error)[:300]}
    def registry():
        nonlocal reg
        reg=EvidenceRegistry(workspace,task['inputs'].values());return reg.data['status']=='complete'
    check('completion_contract',registry)
    if reg is not None:
        check('resolved_parameters',lambda:check_parameters(task,reg))
        def reported():
            for k,v in task['expected'].items():
                m=reg.measurement(k);answer[k]=m['value']
                if not equivalent(m['value'],v,m['unit'],k):return False
            return True
        check('reported_measurements',reported)
        def scientific():
            nonlocal raw
            raw,equal=raw_checks(task,reg)
            if task['kind']=='replay' or task['kind'].startswith('workflow-'):raw.update(replay_checks(task,reg))
            return equal and all(k in raw and equivalent(raw[k],v,unit_for(k),k) for k,v in task['expected'].items())
        check('independent_raw_science',scientific)
        check('plot_clock_and_values',lambda:plot_check(task,reg))
        if task['kind'].startswith('workflow-'):check('report_evidence_and_structure',lambda:report_check(task,reg))
    return {'passed':all(checks.values()),'checks':checks,'check_details':details,'answer':answer,'raw':raw,
            'human_scientific_visual_review':'pending','contract_version':1}
