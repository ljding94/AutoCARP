"""Independent raw-data acceptance; never imports AutoCARP scientific functions."""
from pathlib import Path
import json
import math
import numpy as np
from evaluation.ca09 import oracle as o
from evaluation.ca09.artifacts import find
from evaluation.visuals.prepare import bench


def _constant(x):raise ValueError('Nonfinite JSON constant: '+x)
def load(p):return json.loads(Path(p).read_text(),parse_constant=_constant)
def hashes(root):return {str(p.relative_to(root)):o.sha(p) for p in sorted(Path(root).rglob('*')) if p.is_file()}
def header(root):
    paths=[p for p in Path(root).rglob('*_header.txt') if not p.name.endswith('_trace_header.txt')]
    if len(paths)!=1:raise ValueError('Require one unambiguous bench header')
    return paths[0]
def vm(root):
    paths=list(Path(root).rglob('vm.igb'))
    if len(paths)!=1:raise ValueError('Require one unambiguous Vm recording')
    return paths[0]
def state(root):
    paths=[p for p in Path(root).rglob('*.sv') if 'DrouhardRoberge' in p.read_text()]
    if not paths or len({o.sha(p) for p in paths})!=1:raise ValueError('Require one compatible paced DrouhardRoberge state')
    return paths[0]
def bin_fields(path):
    out={}
    for line in Path(path).read_text().splitlines()[1:]:
        fields=line.split()
        if len(fields)<4:continue
        name=fields[0]
        if Path(name).name!=name:raise ValueError('Bench binary must be an adjacent leaf file')
        key=name.removesuffix('.bin').split('.')[-1]
        if key in out:raise ValueError('Duplicate bench field')
        out[key]=o.sha(Path(path).parent/name)
    if not {'t','Vm'}<=out.keys():raise ValueError('Missing required bench fields')
    return out

def _cell(root,spec):
    h=header(root);bcl=spec['parameters']['bcl_ms']
    if spec['parameters']['model'] not in h.read_text()+h.name:raise ValueError('Wrong cell model')
    return {**o.cell(h,bcl),**o.calcium(h,bcl)}
def _slab(root):
    p=vm(root);_,t,v=o.igb(p)
    return {'nodes':int(v.shape[1]),'frames':len(t),'time_end_ms':float(t[-1]),**o.activation(p)}
def _cv(root):
    row=np.loadtxt(next(Path(root).rglob('results.dat')),ndmin=2)[-1]
    return dict(zip(('speed_m_per_s','intracellular_conductivity_S_per_m','extracellular_conductivity_S_per_m'),map(float,row[:3])))
def _heart(root):
    p=vm(root/'heart');_,t,v=o.igb(p);sv=state(root/'heart-cell');saved=float(sv.read_text().splitlines()[0].split('#')[0])
    loaded=any('read_sv(): Initialization using file:' in log.read_text(errors='replace') for log in (root/'heart').rglob('*.log'))
    return {**o.activation(p),'state_model':'DrouhardRoberge','state_loaded':loaded,'frame_zero_vm_mv':float(v[0,0]),'time_end_ms':float(t[-1]),'all_initial_nodes_match':bool(np.all(np.abs(v[0].astype(float)-saved)<.001))}

def measurements(design,raw_root):
    r=Path(raw_root);kind=design['kind'];c=design['components'];answer={}
    if kind in ('cell','replay','workflow-cell'):answer.update(_cell(r/'pacing',c['pacing']))
    if kind in ('restitution','workflow-cell'):answer.update(o.restitution(next((r/'restitution').rglob('*_APD_restitution.dat'))))
    if kind in ('cv','workflow-tissue'):answer.update(_cv(r/'calibration'))
    if kind in ('slab','workflow-tissue'):answer.update(_slab(r/'slab'))
    if kind in ('organ','workflow-organ'):answer.update(_heart(r))
    if kind=='trace':
        path=r/'trace.igb' if (r/'trace.igb').exists() else r/'vm.igb';h,t,v=o.igb(path)
        answer={'nodes':int(v.shape[1]),'frames':len(t),'time_start_ms':float(t[0]),'time_end_ms':float(t[-1]),'time_step_ms':float(t[1]-t[0]),'quantity_unit':h['unites']}
    if kind=='activation':
        path=r/'vm.igb' if (r/'vm.igb').exists() else vm(r/'heart');_,t,v=o.igb(path)
        answer={'nodes':int(v.shape[1]),'frames':len(t),'time_end_ms':float(t[-1]),**o.activation(path)}
    return answer

def same(actual,expected,key=''):
    if isinstance(expected,dict):return isinstance(actual,dict) and all(k in actual and same(actual[k],v,k) for k,v in expected.items())
    if type(expected) is int:return type(actual) is int and actual==expected
    if isinstance(expected,list):return isinstance(actual,list) and len(actual)==len(expected) and all(same(a,b,key) for a,b in zip(actual,expected))
    tolerance=.11 if 'apd' in key else .000001 if 'cai' in key else .0002 if key=='speed_m_per_s' else .001
    return o.close(actual,expected,tolerance)

def confined(path,root):
    p=Path(path)
    if p.is_symlink() or not p.resolve().is_relative_to(Path(root).resolve()):raise ValueError('Artifact escapes declared tree or is a symlink')
    return p

def raw_equal(task,ws,reference):
    for name,spec in task['components'].items():
        actual=ws/'original'/name;expected=reference/name
        if spec['study']=='cell-pacing':
            a=confined(header(actual),ws/'original');b=header(expected)
            if bin_fields(a)!=bin_fields(b):return False
        elif spec['study'] in ('niederer','organ-pacing'):
            a=confined(vm(actual),ws/'original');b=vm(expected);ah,at,av=o.igb(a);bh,bt,bv=o.igb(b)
            if ah.get('unites')!='mV' or not np.array_equal(at,bt) or not np.array_equal(av,bv):return False
            if spec['study']=='organ-pacing':
                if bin_fields(header(ws/'original/heart-cell'))!=bin_fields(header(reference/'heart-cell')):return False
                if o.sha(state(ws/'original/heart-cell'))!=o.sha(state(reference/'heart-cell')):return False
        elif spec['study']=='apd-restitution':
            a=confined(next(actual.rglob('*_APD_restitution.dat')),ws/'original');b=next(expected.rglob('*_APD_restitution.dat'))
            if not np.array_equal(np.loadtxt(a,usecols=tuple(range(2,10)),ndmin=2),np.loadtxt(b,usecols=tuple(range(2,10)),ndmin=2),equal_nan=True):return False
            if [x.split()[:2] for x in a.read_text().splitlines() if x.strip() and not x.startswith('#')]!=[x.split()[:2] for x in b.read_text().splitlines() if x.strip() and not x.startswith('#')]:return False
        else:
            a=confined(next(actual.rglob('results.dat')),ws/'original');b=next(expected.rglob('results.dat'))
            if not np.array_equal(np.loadtxt(a,ndmin=2),np.loadtxt(b,ndmin=2)):return False
    return True

def plot_data(task,ws):
    kind=task['kind'];r=ws/'original'
    if kind in ('cell','replay','workflow-cell'):
        data,_=bench(header(r/'pacing'));return np.column_stack((data['t'],data['Vm']))
    if kind=='restitution':
        data=o.restitution(next((r/'restitution').rglob('*_APD_restitution.dat')));return np.column_stack((data['di_ms'],data['apd90_ms']))
    if kind=='cv':
        p=next((r/'calibration').rglob('table.dat'));lines=[l.split() for l in p.read_text().splitlines() if l.strip()];col=lines[0].index('CV');return np.column_stack((np.arange(len(lines)-1),[float(l[col]) for l in lines[1:]]))
    p=ws/'inputs/vm.igb' if kind in ('trace','activation') else vm(r/('slab' if kind in ('slab','workflow-tissue') else 'heart'))
    _,t,v=o.igb(p);return np.column_stack((t,v[:,0]))

def replay_check(task,ws):
    kind=task['kind'];primary='pacing' if kind in ('replay','workflow-cell') else 'slab' if kind=='workflow-tissue' else 'heart'
    original=ws/'original';replay=ws/'replay'/primary;snapshot=load(ws/'snapshot.json')
    preserved=bool(snapshot) and snapshot==hashes(original)
    files=list(replay.rglob('*.bin')) if primary=='pacing' else [vm(replay)]
    before=bool(files) and (ws/'snapshot.json').stat().st_mtime_ns<=min(f.stat().st_mtime_ns for f in files)
    equal=(bin_fields(header(original/primary))==bin_fields(header(replay))) if primary=='pacing' else o.sha(vm(original/primary))==o.sha(vm(replay))
    return {'original_preserved':bool(preserved and before),'numerical_replay_equal':bool(equal)}

def pointer(obj,path):
    if path=='':return obj
    if not isinstance(path,str) or not path.startswith('/'):raise ValueError('Invalid RFC6901 pointer')
    for part in path[1:].split('/'):
        key=part.replace('~1','/').replace('~0','~');obj=obj[int(key)] if isinstance(obj,list) else obj[key]
    return obj

def typed_equal(a,b):
    if type(a) is not type(b):return False
    if isinstance(a,list):return len(a)==len(b) and all(typed_equal(x,y) for x,y in zip(a,b))
    if isinstance(a,dict):return a.keys()==b.keys() and all(typed_equal(a[k],b[k]) for k in a)
    return a==b

def report_check(task,ws):
    from PIL import Image
    from pypdf import PdfReader
    spec=load(ws/'report-spec.json');required=('summary','methods','results','limitations','conclusions')
    if spec.get('schema_version')!=1 or not all(spec.get(k) for k in required):return False
    for k in ('methods','results','limitations','conclusions'):
        if not isinstance(spec[k],list) or not all(isinstance(p,str) and p.strip() for p in spec[k]):return False
    arts=spec['artifacts'];byid={a['id']:a for a in arts}
    if len(byid)!=len(arts) or len(spec.get('claims',[]))<3:return False
    figures=[];movies=[]
    for a in arts:
        path=confined(ws/a['path'],ws)
        if not path.is_file():return False
        if a['role']=='figure':
            with Image.open(path) as im:
                if im.format!='PNG':return False
                im.verify()
            figures.append(path)
        if a['role']=='animation':movies.append(path)
    if len({p.resolve() for p in figures})<3 or not {'measurement','run-manifest','replay-evidence'}<={a['role'] for a in arts}:return False
    for claim in spec['claims']:
        a=byid[claim['source_id']];source=load(confined(ws/a['path'],ws))
        if not isinstance(claim.get('unit'),str) or not claim['unit'].strip() or not typed_equal(pointer(source,claim['pointer']),claim['value']):return False
    if (ws/'report/report.json').exists() and not typed_equal(load(ws/'report/report.json'),spec):return False
    pdf=PdfReader(ws/'report/report.pdf');text='\n'.join(p.extract_text() or '' for p in pdf.pages).lower()
    if len(pdf.pages)<2 or len(text)<1000 or not all(w in text for w in ('methods','results','limitations','conclusions')):return False
    if task['kind'] in ('workflow-tissue','workflow-organ'):
        primary='slab' if task['kind']=='workflow-tissue' else 'heart';_,t,_=o.igb(vm(ws/'original'/primary))
        valid=False
        for path in movies:
            with Image.open(path) as im:
                if im.format!='GIF' or getattr(im,'n_frames',1)!=len(t):continue
                im.seek(0);first=im.convert('RGB').tobytes();im.seek(im.n_frames-1);valid=valid or first!=im.convert('RGB').tobytes()
        if not valid:return False
    return True

def grade(task,workspace):
    ws=Path(workspace);checks={};details={};answer={};raw={};kind=task['kind']
    def check(name,fn):
        try:checks[name]=bool(fn())
        except Exception as error:checks[name]=False;details[name]={'error':type(error).__name__,'message':str(error)[:500]}
    def read_answer():
        nonlocal answer
        answer=load(ws/'answer.json');return isinstance(answer,dict)
    check('answer_artifact',read_answer)
    check('reported_measurements',lambda:same(answer,task['expected']))
    def raw_measurements():
        nonlocal raw
        raw=measurements(task,ws/'inputs' if kind in ('trace','activation') else ws/'original')
        if kind=='replay' or kind.startswith('workflow-'):raw.update(replay_check(task,ws))
        return same(raw,task['expected']) and same(answer,raw)
    check('raw_science',raw_measurements)
    if kind not in ('trace','activation'):check('raw_protocol_arrays',lambda:raw_equal(task,ws,Path(task['references_root'])/'tasks'/task['id']))
    else:check('analysis_only_no_new_simulations',lambda:not any(p.suffix in ('.igb','.bin','.sv') for p in (ws/'original').rglob('*') if p.is_file()))
    def plots():
        from PIL import Image
        data=np.genfromtxt(find(ws,'figure.csv'),delimiter=',',skip_header=1,ndmin=2);expected=plot_data(task,ws)
        if expected.shape[0]==0:return data.size==0
        if data.shape!=expected.shape or not np.isfinite(data).all() or not np.allclose(data,expected,atol=1e-6,rtol=0):return False
        with Image.open(find(ws,'figure.png')) as image:
            if image.format!='PNG' or min(image.size)<200:return False
            image.verify()
        return True
    check('plot_clock_and_values',plots)
    if kind.startswith('workflow-'):check('report_evidence_and_structure',lambda:report_check(task,ws))
    return {'passed':all(checks.values()),'checks':checks,'answer':answer,'raw':raw,'check_details':details,'human_scientific_visual_review':'pending'}
