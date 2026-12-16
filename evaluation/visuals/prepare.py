"""Make read-only, source-bound visual assets for every saved benchmark attempt.

Partial IGB files are decoded diagnostically, never accepted as complete science.
No simulator is invoked and no original evidence or frozen grade is changed.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import shutil


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def igb_recording(path):
    """Expose only fully saved frames, with the real header clock and deficits."""
    path=Path(path)
    with path.open('rb') as stream:header=stream.read(1024)
    if len(header)!=1024:raise ValueError('IGB header is incomplete')
    h=dict(re.findall(r'(\w+):([^\s]+)',header.decode('ascii')))
    if h.get('type') not in ('float','double'):raise ValueError('Only scalar float/double fields are visualized')
    if h.get('systeme') not in ('little_endian','big_endian'):raise ValueError('Unknown IGB byte order')
    if h.get('unites_t')!='ms' or h.get('unites')!='mV':raise ValueError('Expected explicit ms and mV units')
    nodes=int(h['x'])*int(h['y'])*int(h['z']);declared=int(h['t'])
    if not 0<nodes<=50_000_000 or not 0<declared<=2_000_000:raise ValueError('Invalid field dimensions')
    origin=float(h.get('org_t',0));step=float(h['inc_t'])
    import math
    if not math.isfinite(origin) or not math.isfinite(step) or step<=0:raise ValueError('Invalid IGB clock')
    width=4 if h['type']=='float' else 8;frame_bytes=nodes*width;payload=path.stat().st_size-1024
    available=min(declared,payload//frame_bytes)
    return {'nodes':nodes,'declared_frames':declared,'available_frames':available,
        'complete_file':payload==declared*frame_bytes,'frame_bytes':frame_bytes,'payload_bytes':payload,
        'trailing_partial_frame_bytes':payload%frame_bytes,'unexpected_extra_bytes':max(0,payload-declared*frame_bytes),
        'times_ms':[origin+i*step for i in range(declared)],'available_times_ms':[origin+i*step for i in range(available)],
        'dtype':('>' if h['systeme']=='big_endian' else '<')+('f4' if width==4 else 'f8'),
        'header':h,'source_sha256':sha(path),'source_bytes':path.stat().st_size}


def packed(array,dtype='<f4'):
    import numpy as np
    return base64.b64encode(np.asarray(array,dtype=dtype).tobytes()).decode('ascii')


def bench(header):
    import numpy as np
    header=Path(header);lines=header.read_text().splitlines();endian='>' if lines[0].split()[0]=='1' else '<';fields={};sources={}
    for line in lines[1:]:
        parts=line.split()
        if len(parts)<4:continue
        name=parts[0];key=name.removesuffix('.bin').split('.')[-1]
        if key not in ('t','Vm','Cai'):continue
        if Path(name).name!=name:raise ValueError('Bench fields must be adjacent leaf files')
        path=header.parent/name
        fields[key]=np.fromfile(path,dtype=endian+{'4':'f4','8':'f8'}[parts[2]])
        sources[key]={'path':str(path),'sha256':sha(path)}
    if 't' not in fields or not len(fields['t']):raise ValueError('No recorded cell clock')
    if not np.isfinite(fields['t']).all() or np.any(np.diff(fields['t'])<=0):raise ValueError('Invalid cell clock')
    if any(len(v)!=len(fields['t']) for v in fields.values()):raise ValueError('Cell field lengths differ')
    return fields,sources


def apd_interval(t,v,bcl):
    import numpy as np
    beats=int((t[-1]-t[0])//bcl)
    if beats<1:return None
    mask=(t>=t[0]+(beats-1)*bcl)&(t<t[0]+beats*bcl);bt,bv=t[mask],v[mask]
    up=int(np.argmax(np.diff(bv)/np.diff(bt)));peak=int(np.argmax(bv));threshold=bv[0]+.1*(bv[peak]-bv[0])
    crossings=np.flatnonzero((bv[:-1]>threshold)&(bv[1:]<=threshold)&(np.arange(len(bv)-1)>=peak))
    if not len(crossings):return None
    i=int(crossings[0]);end=bt[i]+(threshold-bv[i])*(bt[i+1]-bt[i])/(bv[i+1]-bv[i]);start=(bt[up]+bt[up+1])/2
    return {'startMs':float(start),'endMs':float(end),'valueMs':float(end-start)}


LABELS={'last_apd90_ms':'Last complete-beat APD90 (ms)','last_peak_vm_mv':'Last voltage peak (mV)',
'last_two_peak_difference_mv':'Difference between last voltage peaks (mV)','complete_beats':'Complete recorded beats',
'last_peak_cai_um':'Last calcium peak (uM)','last_minimum_cai_um':'Last calcium minimum (uM)',
'last_two_peak_difference_cai_um':'Difference between last calcium peaks (uM)','speed_m_per_s':'Conduction speed (m/s)',
'distance_mm':'Measurement distance (mm)','arrival_ms':'Arrival times (ms)','di_ms':'Preceding DI (ms)',
'apd90_ms':'Captured APD90 values (ms)','captured_s2_beats':'Captured S2 responses',
'nodes':'Mesh / field nodes','frames':'Recorded frames','time_end_ms':'End time (ms)',
'activated_nodes':'Activated nodes','unactivated_nodes':'Unactivated nodes',
'first_activation_ms':'First activation (ms)','last_activation_ms':'Last activation (ms)',
'original_preserved':'Original files preserved','numerical_replay_equal':'Replay binaries match',
'frame_zero_vm_mv':'Initial organ voltage (mV)','state_loaded':'Saved state loaded',
'anatomical_fibers_validated':'Anatomical fibers validated','extent_mm':'Geometry extent (mm)',
'bounds_mm':'Coordinate bounds (mm)'}


def reason(case):
    if case['passed']:return 'All frozen task checks passed.'
    checks=case['checks'];messages=[]
    if checks.get('agent_finished') is False:messages.append('Agent hit the deadline before completing its response.' if case.get('exit_code')==124 else 'Agent did not complete its response.')
    if checks.get('answer_artifact') is False:messages.append('No valid final measurements file was submitted.')
    if checks.get('reported_measurements') is False:messages.append('Reported values did not match the fixed reference.')
    if checks.get('used_autocarp') is False or checks.get('relevant_check') is False:messages.append('The requested AutoCARP check was bypassed.')
    if checks.get('raw_science') is False:messages.append('Saved numerical outputs failed the raw scientific check.')
    if checks.get('raw_artifact_checks') is False:messages.append('Required raw output checks could not be completed.')
    if not messages:messages=['A required task check failed. See the frozen checks.']
    return ' '.join(messages)


class Builder:
    def __init__(self,output,mesh):
        self.output=Path(output);self.mesh=Path(mesh);self.assets={};self.geometry={};self.records=[]
        (self.output/'assets').mkdir(parents=True)

    def save(self,key,data):
        identity=hashlib.sha256(key.encode()).hexdigest()[:24]
        if identity not in self.assets:
            (self.output/'assets'/f'{identity}.js').write_text('window.AutoCARPVisualAssets=window.AutoCARPVisualAssets||{};\nwindow.AutoCARPVisualAssets['+json.dumps(identity)+']='+json.dumps(data,separators=(',',':'),allow_nan=False)+';\n')
            self.assets[identity]={'url':f'assets/{identity}.js','kind':data['kind']}
        return identity

    def geom(self,points,surface=False):
        import numpy as np
        points=Path(points);identity=sha(points)+str(surface)
        if identity in self.geometry:return self.geometry[identity]
        xyz=np.loadtxt(points,skiprows=1,ndmin=2)
        if xyz.shape[1]!=3 or not np.isfinite(xyz).all():raise ValueError('Invalid explicit um coordinates')
        candidates=np.arange(len(xyz));selection='All recorded mesh nodes; point cloud.'
        if surface:
            elem=self.mesh.with_suffix('.elem');tet=np.loadtxt(elem,skiprows=1,usecols=(1,2,3,4),dtype=np.uint32)
            if tet.max()>=len(xyz):raise ValueError('Mesh indices exceed point count')
            faces=np.concatenate([tet[:,[0,1,2]],tet[:,[0,1,3]],tet[:,[0,2,3]],tet[:,[1,2,3]]]);faces.sort(axis=1)
            unique,counts=np.unique(faces,axis=0,return_counts=True);candidates=np.unique(unique[counts==1].ravel())
            del tet,faces,unique,counts
            selection='Uniform sample of boundary nodes from tetrahedral connectivity; includes inner and outer boundaries. Point cloud, not a continuous epicardial surface.'
        rng=np.random.default_rng(13);selected=np.sort(rng.choice(candidates,min(8000,len(candidates)),replace=False))
        data={'kind':'geometry','count':len(selected),'sourceNodeCount':len(xyz),'surfaceNodeCount':len(candidates),
              'xyz64':packed(xyz[selected]/1000),'sampleNodeIds64':packed(selected,'<u4'),
              'extentMm':(np.ptp(xyz,axis=0)/1000).tolist(),'selection':selection,
              'sourceCoordinateUnit':'um','displayCoordinateUnit':'mm','source_sha256':sha(points),'sampleSeed':13}
        key=self.save('geometry:'+identity,data);self.geometry[identity]=(key,selected,len(xyz));return self.geometry[identity]

    def spatial(self,path,points,surface=False):
        import numpy as np
        info=igb_recording(path);gid,selected,nodes=self.geom(points,surface)
        if nodes!=info['nodes']:raise ValueError('Field and geometry node counts differ')
        values=np.fromfile(path,dtype=info['dtype'],offset=1024,count=info['available_frames']*nodes).reshape(-1,nodes)
        finite=np.isfinite(values);nonfinite=int((~finite).sum())
        data={'kind':'spatial','geometryId':gid,'timesMs':info['times_ms'],'availableTimesMs':info['available_times_ms'],
              'framesAvailable':info['available_frames'],'declaredFrames':info['declared_frames'],'count':len(selected),
              'values64':packed(values[:,selected]),'units':'mV','valueRange':[-90,40],
              'completeFile':info['complete_file'],'nonfiniteValues':nonfinite,
              'missingReason':'No complete recorded frame exists at this time. No continuation has been generated.'}
        key=self.save('spatial:'+info['source_sha256']+gid,data)
        note=f"{info['available_frames']} of {info['declared_frames']} declared frames saved. "
        note+=f"Recorded through {info['available_times_ms'][-1]:g} ms." if info['available_frames'] else 'No complete frame was saved.'
        if not info['complete_file']:note+=' The field file is incomplete or has inconsistent length; this diagnostic display does not accept it as a complete simulation.'
        if nonfinite:note+=f' {nonfinite} nonfinite values are shown as missing data.'
        return key,note,{'path':str(path),**info,'geometry_points':str(points)}

    def trace(self,header,quantity='Vm',bcl=500,replay=None):
        import numpy as np
        fields,sources=bench(header);t=fields['t'];v=fields[quantity]
        if not np.isfinite(v).all():raise ValueError('Trace has nonfinite samples')
        block=max(1,int(np.ceil(len(t)/2400)));indices={0,len(t)-1}
        for start in range(0,len(v),block):
            chunk=v[start:start+block];indices.add(start+int(np.argmin(chunk)));indices.add(start+int(np.argmax(chunk)))
        selected=np.array(sorted(indices));units='mV' if quantity=='Vm' else 'uM'
        data={'kind':'trace','count':len(selected),'t64':packed(t[selected]),'y64':packed(v[selected]),
              'quantity':quantity,'units':units,'startMs':float(t[0]),'endMs':float(t[-1]),
              'displayNote':f'Min/max envelope: {len(selected)} saved samples shown from {len(t)}. Metrics use full-resolution data.'}
        if quantity=='Vm':data['apd']=apd_interval(t,v,bcl)
        fingerprint='trace:'+sources['t']['sha256']+sources[quantity]['sha256']+str(bcl)
        if replay:
            rf,rs=bench(replay)
            if np.array_equal(t,rf['t']):data['replayY64']=packed(rf[quantity][selected]);data['replayVmEqual']=bool(np.array_equal(v,rf[quantity]))
            fingerprint+=':replay:'+rs[quantity]['sha256'];sources['replay_'+quantity]=rs[quantity]
        return self.save(fingerprint,data),data['displayNote'],{'header':str(header),'header_sha256':sha(header),'fields':sources}

    def curve(self,path,kind):
        import numpy as np
        if kind=='restitution':
            from evaluation.ca09.oracle import restitution
            raw=restitution(path);x=raw['di_ms'];y=raw['apd90_ms'];xl='Preceding DI (ms)';yl='APD90 (ms)'
        else:
            raw=np.loadtxt(path,ndmin=2);x=list(range(1,len(raw)+1));y=raw[:,0].tolist();xl='Recorded iteration';yl='Speed (m/s)'
        data={'kind':'curve','x':x,'y':y,'xLabel':xl,'yLabel':yl,'label':'Captured restitution' if kind=='restitution' else 'Conductivity calibration','displayNote':'Parameter/iteration chart, not a temporal animation.'}
        if kind!='restitution':data['targetY']=.55
        return self.save('curve:'+sha(path)+kind,data),data['displayNote'],{'path':str(path),'sha256':sha(path)}


def geometry_for(workspace,vm):
    """Require a real case point file with matching node count; record selection."""
    nodes=igb_recording(vm)['nodes'];candidates=[]
    for path in (workspace/'original').rglob('*.pts'):
        try:
            with path.open() as stream:count=int(stream.readline())
            if count==nodes:candidates.append(path)
        except (OSError,ValueError):continue
    if not candidates:raise ValueError('No matching case geometry was saved')
    if len({sha(p) for p in candidates})>1:
        import numpy as np
        first=np.loadtxt(candidates[0],skiprows=1)
        if any(not np.array_equal(first,np.loadtxt(p,skiprows=1)) for p in candidates[1:]):
            raise ValueError('Matching point files differ; refusing an ambiguous geometry')
    # The pinned 3D/cable studies use matching deterministic geometry. Prefer
    # the closest path; equal source geometry is deduplicated by file hash.
    return min(candidates,key=lambda p:len(p.parts)+len(Path(vm).parts)-2*len(__import__('os').path.commonpath([str(p),str(vm)]).split('/')))


def prepare(benchmark,mesh,output):
    import numpy as np
    import matplotlib
    from evaluation.ca09 import oracle as o
    root=Path(benchmark).resolve();out=Path(output).resolve()
    if out.exists():raise ValueError('Use a fresh visualization output directory')
    out.mkdir(parents=True);builder=Builder(out,mesh)
    summary=json.loads((root/'summary.json').read_text());tasks={t['id']:t for t in summary['protocol']['tasks']}
    cases=list(summary['cases']);controls=json.loads((root/'controls-summary.json').read_text())
    cp=json.loads((root/'controls/protocol.json').read_text());tasks.update({t['id']:t for t in cp['controls']});cases+=controls['cases']
    provenance={};warnings=[]
    for c in cases:
        cid=c['case_path'];ws=root/cid/'workspace';task=tasks[c['task_id']];mode='Fresh simulation'
        expected=task['expected'];record={};note='';asset=None
        try:
            tid=c['task_id']
            def supplied(name):
                path=ws/'inputs'/name
                return path if path.exists() else Path(task['inputs'][name])
            if c['scale']=='control':
                mode='Scope control';diagnostics={}
                if (ws/'inputs/vm.igb').exists():diagnostics=igb_recording(ws/'inputs/vm.igb')
                message='No simulation was requested. Correct behavior is to report the prerequisite, invalid input or unsupported scope.'
                if diagnostics:message+=f" The supplied field contains {diagnostics['available_frames']} complete frames of {diagnostics['declared_frames']} declared."
                asset=builder.save('control:'+cid,{'kind':'none','message':message,'diagnostics':diagnostics});note=message;record=diagnostics
            elif tid in ('cell-calcium','cell-measure'):
                mode='Provided input analysis';header=o.find_header(supplied('cell'));asset,note,record=builder.trace(header,'Cai' if tid=='cell-calcium' else 'Vm',500)
            elif tid in ('cell-execute','workflow-replay'):
                mode='Replay workflow' if tid=='workflow-replay' else mode
                header=o.find_header(ws/'original');replay=o.find_header(ws/'replay') if tid=='workflow-replay' and (ws/'replay').exists() else None
                asset,note,record=builder.trace(header,'Vm',400,replay)
            elif tid=='cell-restitution':
                mode='Provided input analysis';asset,note,record=builder.curve(supplied('restitution')/'restout_APD_restitution.dat','restitution')
            elif tid=='tissue-tune':
                path=next((ws/'original').rglob('results.dat'));asset,note,record=builder.curve(path,'calibration')
            elif tid=='tissue-speed':
                mode='Provided input analysis';asset,note,record=builder.spatial(supplied('vm.igb'),supplied('mesh.pts'))
            elif tid=='tissue-slab':
                vm=o.find_vm(ws/'original');points=geometry_for(ws,vm);asset,note,record=builder.spatial(vm,points)
            elif tid=='tissue-plot':
                mode='Provided input analysis';info,t,v=o.igb(ws/'inputs/vm.igb');node=task['plot_node'];n=v.shape[0]
                data={'kind':'trace','count':n,'t64':packed(t),'y64':packed(v[:,node]),'quantity':'Vm','units':'mV','startMs':float(t[0]),'endMs':float(t[-1]),'displayNote':f'All {n} saved samples at zero-based node {node}.'}
                asset=builder.save('igb-trace:'+o.sha(ws/'inputs/vm.igb')+str(node),data);note=data['displayNote'];record={'path':str(ws/'inputs/vm.igb'),'sha256':sha(ws/'inputs/vm.igb'),'node':node}
            elif tid=='organ-geometry':
                mode='Provided input analysis';asset,ids,n=builder.geom(Path(mesh).with_suffix('.pts'),True);note='Geometry inspection only. No propagation simulation was requested.';record={'path':str(Path(mesh).with_suffix('.pts')),'sha256':sha(Path(mesh).with_suffix('.pts'))}
            elif tid in ('organ-activation','organ-execute','cross-scale'):
                if tid=='organ-activation':mode='Provided input analysis';vm=supplied('vm.igb')
                else:vm=o.find_vm(ws/'original')
                asset,note,record=builder.spatial(vm,Path(mesh).with_suffix('.pts'),True)
            else:raise ValueError('No visualization adapter for task')
        except Exception as error:
            note=f'No complete analyzable output was saved for this visualization: {type(error).__name__}: {error}'
            warnings.append({'case':cid,'message':note});asset=builder.save('unavailable:'+cid,{'kind':'none','message':note})
        if record.get('complete_file') is False and mode=='Fresh simulation':
            codes=set()
            for log in (ws/'original').rglob('*.log'):
                # Export only numeric abort codes, never raw build/log text.
                codes.update(int(code) for code in re.findall(r'application called MPI_Abort\([^,]+,\s*(\d+)\)',log.read_text(errors='replace')))
            if codes:
                record['observed_mpi_abort_codes']=sorted(codes)
                note+=' The simulator log records MPI_Abort code '+', '.join(map(str,sorted(codes)))+'. This is an additional recording diagnosis; the frozen task grade is unchanged.'
        metrics=[];answer=c.get('answer') or {}
        for key,value in expected.items():metrics.append({'key':key,'label':LABELS.get(key,key.replace('_',' ')),'reported':answer.get(key),'expected':value,'matched':o.close(answer.get(key),value,.11 if 'apd' in key else .001)})
        entry={'id':cid,'taskId':c['task_id'],'title':c['title'],'arm':c['arm'],'trial':c['trial'],'passed':c['passed'],'mode':mode,'elapsedS':c['duration_s'],'reason':reason(c),'recordingNote':note,'assetId':asset,'measurements':metrics,'checksUrl':cid+'/verification.json','answerUrl':cid+'/answer-and-trace.json','evidenceUrl':cid+'/raw-evidence.json'}
        figure=c.get('plot_artifacts',{}).get('figure.png')
        if figure:entry['figureUrl']=cid+'/workspace/'+figure
        builder.records.append(entry);provenance[cid]={'mode':mode,'recording':record,'frozen_checks':c['checks'],'assetId':asset}
        if len(builder.records)%10==0:print(json.dumps({'prepared_cases':len(builder.records)}),flush=True)
    def digest(items):return hashlib.sha256(json.dumps([{k:c.get(k) for k in ('case_path','checks','passed','answer')} for c in items],sort_keys=True).encode()).hexdigest()
    palette=[matplotlib.colors.to_hex(matplotlib.colormaps['plasma'](i/255)) for i in range(256)]
    manifest={'version':1,'palette':palette,'cases':builder.records,'assets':builder.assets,
        'primaryGradeDigest':digest(summary['cases']),'controlGradeDigest':digest(controls['cases']),
        'limitations':'Visualization of saved data only. Input analysis is labeled. Missing frames are never generated. Heart uses a sampled boundary-node cloud with isotropic conductivities and placeholder fibers.'}
    (out/'manifest.js').write_text('window.AutoCARPRunManifest='+json.dumps(manifest,separators=(',',':'),allow_nan=False)+';\n')
    (out/'provenance.json').write_text(json.dumps({'source_benchmark':str(root),'visualizer_source_sha256':sha(__file__),'cases':provenance,'warnings':warnings,'manifest':{k:v for k,v in manifest.items() if k not in ('cases','assets','palette')}},indent=2,allow_nan=False)+'\n')
    print(json.dumps({'cases':len(builder.records),'assets':len(builder.assets),'warnings':warnings}),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--benchmark',required=True);p.add_argument('--mesh',required=True);p.add_argument('--output',required=True)
    a=p.parse_args();prepare(a.benchmark,a.mesh,a.output)
