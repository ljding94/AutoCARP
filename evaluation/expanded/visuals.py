"""Saved-source inspection for every CA-16 attempt, including incomplete outputs."""
import base64
import hashlib
import json
from pathlib import Path
import shutil
import numpy as np
from evaluation.ca09 import oracle as o
from evaluation.visuals.prepare import Builder,packed,igb_recording,geometry_for,reason,LABELS,sha


def prepare(root,mesh):
    import matplotlib
    root=Path(root);out=root/'visualizations';out.mkdir(exist_ok=False)
    b=Builder(out,mesh);summary=json.loads((root/'summary.json').read_text());tasks={t['id']:t for t in summary['protocol']['tasks']};provenance={};warnings=[]
    for case in summary['cases']:
        task=tasks[case['task_id']];ws=root/case['case_path']/'workspace';kind=task['kind'];mode='Provided input analysis' if kind in ('trace','activation') else 'Replay workflow' if kind=='replay' or kind.startswith('workflow-') else 'Fresh simulation';record={}
        try:
            original=ws/'original'
            if kind in ('cell','replay','workflow-cell'):
                p=o.find_header(original/'pacing');replay=o.find_header(ws/'replay/pacing') if (ws/'replay/pacing').exists() else None
                asset,note,record=b.trace(p,'Vm',task['components']['pacing']['parameters']['bcl_ms'],replay)
            elif kind=='restitution':asset,note,record=b.curve(next((original/'restitution').rglob('*_APD_restitution.dat')),'restitution')
            elif kind=='cv':
                table=next((original/'calibration').rglob('table.dat'));lines=[x.split() for x in table.read_text().splitlines() if x.strip()];column=lines[0].index('CV');ys=[float(x[column]) for x in lines[1:]]
                data={'kind':'curve','x':list(range(len(ys))),'y':ys,'xLabel':'Calibration iteration (zero-based)','yLabel':'CV (m/s)','targetY':task['components']['calibration']['parameters']['velocity_m_per_s'],'displayNote':'Actual table.dat iteration history; not a time animation.'};asset=b.save('cv:'+sha(table),data);note=data['displayNote'];record={'path':str(table),'sha256':sha(table)}
            else:
                vm=ws/'inputs/vm.igb' if kind in ('trace','activation') else o.find_vm(original/('slab' if kind in ('slab','workflow-tissue') else 'heart'))
                info=igb_recording(vm);record={'path':str(vm),**info}
                if len(info['times_ms'])>20000:raise ValueError('Recording exceeds bounded visualization frame count; raw source retained')
                points=Path(task['inputs']['heart.pts']) if kind in ('organ','activation','workflow-organ') else Path(task['inputs']['mesh.pts']) if kind=='trace' else geometry_for(ws,vm)
                gid,ids,nodes=b.geom(points,False)
                if nodes!=info['nodes']:raise ValueError('Actual field/geometry node count mismatch')
                stride=max(1,int(np.ceil(info['declared_frames']/300)));selected=list(range(0,info['declared_frames'],stride))
                if selected[-1]!=info['declared_frames']-1:selected.append(info['declared_frames']-1)
                actual=[i for i in selected if i<info['available_frames']]
                if actual:
                    mm=np.memmap(vm,dtype=info['dtype'],mode='r',offset=1024,shape=(info['available_frames'],nodes));v=np.asarray(mm[np.ix_(actual,ids)]);del mm
                else:v=np.empty((0,len(ids)),dtype='<f4')
                data={'kind':'spatial','geometryId':gid,'timesMs':[info['times_ms'][i] for i in selected],'availableTimesMs':[info['times_ms'][i] for i in actual],'framesAvailable':len(actual),'declaredFrames':len(selected),'count':len(ids),'values64':packed(v),'units':'mV','valueRange':[-90,40],'completeFile':info['complete_file'],'nonfiniteValues':int((~np.isfinite(v)).sum()),'missingReason':'No complete saved frame exists here. No continuation was generated.'}
                asset=b.save('spatial:'+info['source_sha256']+gid,data);note=f"{info['available_frames']}/{info['declared_frames']} actual frames saved; {len(actual)} selected for display, no interpolation. Coarse volume node cloud, explicit um to mm conversion."
                record.update(geometry_points=str(points),geometry_sha256=sha(points),selected_frame_indices=actual,display_frame_stride=stride)
            metrics=[{'key':k,'label':LABELS.get(k,k.replace('_',' ')),'reported':(case.get('answer') or {}).get(k),'expected':v,'matched':o.close((case.get('answer') or {}).get(k),v,.11 if 'apd' in k else .000001 if 'cai' in k else .0002 if k=='speed_m_per_s' else .001)} for k,v in task['expected'].items()]
        except Exception as error:
            note=f'No usable recording for this view: {type(error).__name__}: {error}';warnings.append({'case':case['case_path'],'message':note});asset=b.save('missing:'+case['case_path'],{'kind':'none','message':note});metrics=[]
        cid=case['case_path'];entry={'id':cid,'taskId':case['task_id'],'title':case['title'],'arm':case['arm'],'trial':case['trial'],'passed':case['passed'],'mode':mode,'elapsedS':case['duration_s'],'reason':reason(case),'recordingNote':note,'assetId':asset,'measurements':metrics,'checksUrl':cid+'/verification.json','answerUrl':cid+'/answer-and-trace.json','evidenceUrl':cid+'/raw-evidence.json'}
        if (ws/'figure.png').is_file():entry['figureUrl']=cid+'/workspace/figure.png'
        b.records.append(entry);provenance[cid]={'recording':record,'mode':mode,'assetId':asset,'checks':case['checks']}
    palette=[matplotlib.colors.to_hex(matplotlib.colormaps['plasma'](i/255)) for i in range(256)]
    manifest={'version':1,'palette':palette,'cases':b.records,'assets':b.assets,'limitations':'Saved-source visuals only. Supplied-input analyses and missing/incomplete recordings are labeled. No interpolated simulation data; volume-node point clouds are not anatomical surfaces.'}
    (out/'manifest.js').write_text('window.AutoCARPRunManifest='+json.dumps(manifest,separators=(',',':'),allow_nan=False)+';\n')
    (out/'provenance.json').write_text(json.dumps({'visualizer_sha256':sha(__file__),'cases':provenance,'warnings':warnings},indent=2,allow_nan=False)+'\n')
    for name in ('inspector.js','inspector.css'):shutil.copy2(Path(__file__).parents[1]/'visuals/static'/name,out/name)
    return manifest


def movies(root,manifest):
    """One reusable GIF per unique spatial recording, shared by matched attempts."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation,PillowWriter
    from evaluation.visuals.export import load_asset,array
    root=Path(root);exports={}
    for c in manifest['cases']:
        identity=c['assetId']
        if identity in exports:continue
        a=load_asset(root,manifest,identity)
        if a['kind']!='spatial' or not a['framesAvailable']:continue
        g=load_asset(root,manifest,a['geometryId']);xyz=array(g['xyz64'],(-1,3));v=array(a['values64'],(a['framesAvailable'],a['count']))
        fig=plt.figure(figsize=(7.2,4.8),layout='constrained');ax=fig.add_subplot(projection='3d');ax.view_init(20,-65);ax.set(xlabel='x (mm)',ylabel='y (mm)',zlabel='z (mm)');ax.set_box_aspect(np.maximum(np.ptp(xyz,axis=0),.01))
        cloud=ax.scatter(*xyz.T,c=v[0],s=2.2,cmap='plasma',vmin=-90,vmax=40);fig.colorbar(cloud,ax=ax,label='Vm (mV)',shrink=.65,pad=.08);title=ax.set_title('Saved voltage')
        fig.supxlabel('Actual saved frames; no interpolation. Volume node cloud. Playback 10 frames/s.',fontsize=8)
        def update(i):cloud.set_array(v[i]);title.set_text(f"Saved voltage - {a['availableTimesMs'][i]:g} ms");return cloud,title
        target=identity+'.gif';FuncAnimation(fig,update,frames=len(v),interval=100).save(root/target,writer=PillowWriter(fps=10),dpi=90);plt.close(fig)
        exports[identity]={'path':target,'source_asset':identity,'saved_times_ms':a['availableTimesMs'],'fps':10,'sha256':sha(root/target)}
    (root/'animation-provenance.json').write_text(json.dumps(exports,indent=2)+'\n');return exports
