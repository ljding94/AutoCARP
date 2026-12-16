"""Export shareable GIFs from the same source-bound assets as the inspector."""
import argparse
import base64
import json
from pathlib import Path


def load_manifest(root):
    text=(root/'manifest.js').read_text();return json.loads(text.split('=',1)[1].rstrip(';\n'))


def load_asset(root,manifest,identity):
    text=(root/manifest['assets'][identity]['url']).read_text().splitlines()[-1]
    return json.loads(text.split('=',1)[1].rstrip(';\n'))


def array(text,shape):
    import numpy as np
    return np.frombuffer(base64.b64decode(text),dtype='<f4').reshape(shape)


def export(root):
    import numpy as np
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation,PillowWriter
    root=Path(root);manifest=load_manifest(root);cases={c['id']:c for c in manifest['cases']}
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10})
    ids=['pi/organ-execute/trial-2/autocarp','pi/organ-execute/trial-3/autocarp']
    assets=[load_asset(root,manifest,cases[c]['assetId']) for c in ids]
    geometries=[load_asset(root,manifest,a['geometryId']) for a in assets]
    xyz=[array(g['xyz64'],(-1,3)) for g in geometries]
    values=[array(a['values64'],(a['framesAvailable'],a['count'])) for a in assets]
    times=assets[0]['timesMs'];sequence=list(range(len(times)))+[len(times)-1]*2
    fig=plt.figure(figsize=(10.5,5.2),layout='constrained');clouds=[];axes=[]
    for i,(points,a) in enumerate(zip(xyz,assets)):
        ax=fig.add_subplot(1,2,i+1,projection='3d');axes.append(ax)
        first=values[i][0] if a['framesAvailable'] else np.full(len(points),np.nan)
        cloud=ax.scatter(*points.T,c=first if a['framesAvailable'] else '#9caab3',cmap='plasma' if a['framesAvailable'] else None,vmin=-90 if a['framesAvailable'] else None,vmax=40 if a['framesAvailable'] else None,s=2.2,alpha=.8)
        clouds.append(cloud);ax.set(xlabel='x (mm)',ylabel='y (mm)',zlabel='z (mm)');ax.set_box_aspect(np.ptp(points,axis=0));ax.view_init(20,-65)
        ax.set_title('PASS - AutoCARP trial 2' if i==0 else 'FAIL - AutoCARP trial 3',fontweight='bold',color='#166c63' if i==0 else '#a44924')
        if not a['framesAvailable']:ax.text2D(.5,.58,'NO COMPLETE\nVOLTAGE FRAME',ha='center',va='center',transform=ax.transAxes,color='#a44924',fontweight='bold',bbox={'facecolor':'white','alpha':.92,'edgecolor':'#cc9f8b','pad':8})
    bar=fig.colorbar(clouds[0],ax=axes,label='Transmembrane voltage (mV)',shrink=.65,pad=.015);bar.set_ticks([-90,-25,40])
    title=fig.suptitle('Saved heart simulation - 0 ms',fontsize=14,fontweight='bold')
    fig.supxlabel('Same requested task, different attempts. Recorded frames only.\nCoarse isotropic anatomy; boundary-node cloud; no physiological validation.',fontsize=9)
    def update(j):
        title.set_text(f'Saved heart simulation - {times[j]:g} ms')
        for i,a in enumerate(assets):
            if j<a['framesAvailable']:clouds[i].set_array(values[i][j])
        return [title,*clouds]
    FuncAnimation(fig,update,frames=sequence,interval=500).save(root/'heart-comparison.gif',writer=PillowWriter(fps=2),dpi=100)
    update(len(times)-1);fig.savefig(root/'heart-comparison.png',dpi=150);plt.close(fig)
    cid='pi/tissue-slab/trial-3/autocarp';a=load_asset(root,manifest,cases[cid]['assetId']);g=load_asset(root,manifest,a['geometryId'])
    points=array(g['xyz64'],(-1,3));v=array(a['values64'],(a['framesAvailable'],a['count']))
    fig=plt.figure(figsize=(8,4.8),layout='constrained');ax=fig.add_subplot(projection='3d')
    cloud=ax.scatter(*points.T,c=v[0],cmap='plasma',vmin=-90,vmax=40,s=7);ax.set(xlabel='x (mm)',ylabel='y (mm)',zlabel='z (mm)');ax.set_box_aspect(np.ptp(points,axis=0));ax.view_init(24,-65)
    for axis in (ax.xaxis,ax.yaxis,ax.zaxis):axis.labelpad=9
    fig.colorbar(cloud,ax=ax,label='Vm (mV)',shrink=.65,pad=.09);title=ax.set_title('Recorded 3D tissue propagation - 0 ms')
    fig.supxlabel('Actual accepted AutoCARP attempt, trial 3. 1 ms spatial samples, no interpolation.',fontsize=9)
    def step(j):cloud.set_array(v[j]);title.set_text(f'Recorded 3D tissue propagation - {a["availableTimesMs"][j]:g} ms');return cloud,title
    FuncAnimation(fig,step,frames=range(a['framesAvailable']),interval=100).save(root/'tissue-propagation.gif',writer=PillowWriter(fps=10),dpi=100)
    step(a['framesAvailable']-1);fig.savefig(root/'tissue-propagation.png',dpi=150);plt.close(fig)
    manifest['downloads']=[{'label':'Heart success/failure GIF','url':'heart-comparison.gif'},{'label':'3D tissue propagation GIF','url':'tissue-propagation.gif'}]
    (root/'manifest.js').write_text('window.AutoCARPRunManifest='+json.dumps(manifest,separators=(',',':'),allow_nan=False)+';\n')
    (root/'animation-provenance.json').write_text(json.dumps({'heart_cases':ids,'heart_recorded_times_ms':times,'heart_playback_frame_indices':sequence,'heart_note':'Last frame repeated only to pause playback; missing frames are never generated. Failed case has no complete voltage frame.','tissue_case':cid,'tissue_recorded_times_ms':a['availableTimesMs'],'tissue_playback_fps':10,'data_source':'The same sampled raw-data assets used by the interactive inspector. Full source hashes are in provenance.json.'},indent=2)+'\n')
    print('Exported heart-comparison.gif and tissue-propagation.gif',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root');export(p.parse_args().root)
