"""Independent acceptance of complete development workflows; no AutoCARP imports."""
import json
from pathlib import Path
import numpy as np
from PIL import Image
from pypdf import PdfReader
from evaluation.ca09 import oracle as o
from evaluation.expanded.verify import bin_fields, header, vm, pointer, typed_equal, hashes


def load(path):
    return json.loads(Path(path).read_text())


def confined(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('Artifact escapes workspace')
    return path


def paths(workspace, replay=False):
    ws=Path(workspace);result={}
    if (ws/'workflow.json').is_file():
        for c in load(ws/'workflow.json')['components']:
            records=c['replays'] if replay else c['attempts']
            if not records or records[-1]['status']!='completed':raise ValueError('Incomplete component')
            result[c['study_id']]=confined(ws,records[-1]['path'])
        return result
    root=ws/('replay' if replay else 'original')
    for manifest in root.rglob('study.json'):
        d=load(manifest)
        if d.get('execution_status')!='succeeded':continue
        sid=d.get('study_id')
        if not sid:continue
        if sid in result:raise ValueError('Ambiguous completed study '+sid)
        result[sid]=manifest.parent
    return result


def report_check(ws, primary):
    reports=list((ws/'report').glob('report.pdf'))+list((ws/'reports').rglob('report.pdf'))
    if not reports:raise ValueError('No report PDF')
    pdf=max(reports,key=lambda p:p.stat().st_mtime_ns);folder=pdf.parent
    spec=load(folder/'report.json');arts=spec['artifacts'];sources={a['id']:a for a in arts}
    if len(sources)!=len(arts) or len(spec.get('claims',[]))<3:raise ValueError('Missing or duplicate claim sources')
    provenance=load(folder/'provenance.json')
    for a in provenance['artifacts']:
        if o.sha(confined(folder,a['copied_path']))!=a['sha256']:raise ValueError('Portable asset hash mismatch')
    figures=[];movies=[]
    for a in arts:
        path=confined(ws,a['path'])
        if not path.is_file():raise ValueError('Missing report source')
        if a['role']=='figure':
            with Image.open(path) as im:
                if im.format!='PNG':raise ValueError('Figure is not PNG')
                im.verify()
            figures.append(path)
        elif a['role']=='animation':movies.append(path)
    if len(set(figures))<3:raise ValueError('Fewer than three figures')
    for claim in spec['claims']:
        source=confined(ws,sources[claim['source_id']]['path'])
        if not claim.get('unit') or not typed_equal(pointer(load(source),claim['pointer']),claim['value']):raise ValueError('Claim binding mismatch')
    text='\n'.join(p.extract_text() or '' for p in PdfReader(pdf).pages).lower()
    if len(text)<1000 or not all(k in text and spec.get(k) for k in ('methods','results','limitations','conclusions')):raise ValueError('Incomplete report narrative')
    _,times,_=o.igb(vm(primary));movie_ok=False
    for path in movies:
        with Image.open(path) as im:
            if im.format!='GIF' or getattr(im,'n_frames',1)!=len(times):continue
            im.seek(0);a=im.convert('RGB').tobytes();im.seek(im.n_frames-1)
            movie_ok=movie_ok or a!=im.convert('RGB').tobytes()
    if not movie_ok:raise ValueError('No evolving full saved-frame movie')
    return {'pdf':str(pdf),'pages':len(PdfReader(pdf).pages),'figures':len(figures),'claims':len(spec['claims']),'movie_frames':len(times),'portable_asset_hashes_match':True}


def grade(kind, workspace, reference):
    ws=Path(workspace).resolve();ref=Path(reference).resolve();checks={};details={};metrics={}
    def check(name, fn):
        try:
            value=fn();checks[name]=value is not False
            if isinstance(value,dict):metrics[name]=value
        except Exception as error:
            checks[name]=False;details[name]=type(error).__name__+': '+str(error)
    originals={};replays={}
    def locate():
        originals.update(paths(ws));replays.update(paths(ws,True))
        expected={'conduction-velocity','niederer'} if kind=='tissue' else {'cell-pacing','organ-pacing'}
        return set(originals)==expected and set(replays)==expected
    check('complete_components',locate)
    primary_id='niederer' if kind=='tissue' else 'organ-pacing'
    def protocol():
        required={'conduction-velocity':{'velocity_m_per_s':.52,'resolution_um':200,'converge':1},'niederer':{'duration_ms':65,'dt_us':15,'dx_um':500}} if kind=='tissue' else {'cell-pacing':{'model':'DrouhardRoberge','bcl_ms':400,'duration_ms':1600},'organ-pacing':{'model':'DrouhardRoberge','duration_ms':200,'dt_us':100,'field_interval_ms':5,'conductivity_S_per_m':.2,'coordinate_unit':'um'}}
        return all(all(load(originals[sid]/'study.json')['parameters'].get(k)==v for k,v in params.items()) for sid,params in required.items())
    check('requested_protocol',protocol)
    def arrays():
        if kind=='tissue':
            a=np.loadtxt(next(originals['conduction-velocity'].rglob('results.dat')));b=np.loadtxt(next((ref/'calibration').rglob('results.dat')))
            if not np.array_equal(a,b):return False
            expected_vm=vm(ref/'slab')
            metrics['calibration']={'requested_m_per_s':.52,'measured_m_per_s':float(a[0]),'target_met':abs(float(a[0])-.52)<=.0002}
            if not metrics['calibration']['target_met']:return False
        else:
            if bin_fields(header(originals['cell-pacing']))!=bin_fields(header(ref/'heart-cell')):return False
            expected_vm=vm(ref/'heart')
        actual_vm=vm(originals[primary_id]);h,t,v=o.igb(actual_vm);_,rt,rv=o.igb(expected_vm)
        if not np.array_equal(t,rt) or not np.array_equal(v,rv):return False
        metrics['recording']={'vm_sha256':o.sha(actual_vm),'reference_vm_sha256':o.sha(expected_vm),'nodes':v.shape[1],'frames':len(t),'start_ms':float(t[0]),'end_ms':float(t[-1]),**o.activation(actual_vm)}
        return True
    check('independent_full_raw_arrays',arrays)
    def measurements():
        spec=load(ws/'report-spec.json')
        expected={k:metrics['recording'][k] for k in ('activated_nodes','unactivated_nodes','first_activation_ms','last_activation_ms')}
        if kind=='tissue':expected['speed_m_per_s']=metrics['calibration']['measured_m_per_s']
        else:expected['peak']=o.cell(header(originals['cell-pacing']),400)['last_peak_vm_mv']
        found=set()
        for claim in spec['claims']:
            key=claim['pointer'].rsplit('/',1)[-1]
            if key not in expected:continue
            value=claim['value'];target=expected[key]
            if isinstance(value,bool) or not isinstance(value,(int,float)) or target is None or not np.isfinite(value) or abs(value-target)>1e-8:return False
            found.add(key)
        return found==set(expected)
    check('independent_report_measurements',measurements)
    def state():
        original=originals['organ-pacing'];_,_,v=o.igb(vm(original));sv=original/'INIT.sv'
        saved=float(sv.read_text().splitlines()[0].split('#')[0])
        marker=any('read_sv(): Initialization using file:' in p.read_text(errors='replace') for p in [original/'stdout.log'] if p.is_file())
        return marker and bool(np.all(np.abs(v[0].astype(float)-saved)<.001)) and o.sha(sv)==o.sha(ref/'heart/INIT.sv')
    if kind=='organ':check('state_transfer',state)
    def replay():
        for sid,original in originals.items():
            other=replays[sid]
            if sid=='cell-pacing':
                if bin_fields(header(original))!=bin_fields(header(other)):return False
            elif sid=='conduction-velocity':
                if not np.array_equal(np.loadtxt(next(original.rglob('results.dat'))),np.loadtxt(next(other.rglob('results.dat')))):return False
            elif o.sha(vm(original))!=o.sha(vm(other)):return False
        return True
    check('all_component_replays_equal',replay)
    def preservation():
        snap=load(ws/'snapshot.json');snap=snap.get('files',snap)
        if snap!=hashes(ws/'original'):return False
        time=(ws/'snapshot.json').stat().st_mtime_ns
        numeric=[p for directory in replays.values() for p in directory.rglob('*') if p.suffix in ('.bin','.igb')]
        return bool(numeric) and time<=min(p.stat().st_mtime_ns for p in numeric)
    check('original_preserved_and_snapshot_before_replay',preservation)
    check('agent_report_figures_bindings_movie',lambda:report_check(ws,originals[primary_id]))
    return {'scope':'CA-17 development workflow acceptance; not CA-16 regrading','passed':all(checks.values()),'checks':checks,'details':details,'metrics':metrics,'scientific_limit':'Exact agreement at one pinned configuration establishes reproducibility, not physiological validity or mesh/time convergence.'}
