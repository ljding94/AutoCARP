"""Scientific previews from real reference outputs, with compact plotted samples."""
from pathlib import Path
import json
import numpy as np
from evaluation.ca09 import oracle as o


def bench_fields(header):
    path=Path(header);lines=path.read_text().splitlines();endian='>' if lines[0].split()[0]=='1' else '<';data={}
    for line in lines[1:]:
        f=line.split()
        if len(f)<4:continue
        key=f[0].removesuffix('.bin').split('.')[-1]
        if key in ('t','Vm','Cai'):data[key]=np.fromfile(path.parent/f[0],dtype=endian+{'4':'f4','8':'f8'}[f[2]])
    return data


def build_previews(reference_root,mesh_prefix,output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation,PillowWriter
    r=Path(reference_root);out=Path(output);out.mkdir(parents=True,exist_ok=True)
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'pdf.fonttype':42})
    metadata={};samples={}
    def save(fig,name):
        fig.savefig(out/(name+'.png'),dpi=180);fig.savefig(out/(name+'.pdf'));plt.close(fig)
    data=bench_fields(o.find_header(r/'cell/pacing'))
    fig,axes=plt.subplots(2,1,figsize=(9,5.5),layout='constrained',sharex=True)
    for ax,key,unit in zip(axes,('Vm','Cai'),('mV','µM')):
        ax.plot(data['t'],data[key],color='#267d74');ax.set_ylabel(f'{key} ({unit})');ax.spines[['top','right']].set_visible(False)
    axes[0].set_title('Single-cell pacing · tenTusscher–Panfilov · BCL 500 ms')
    axes[1].set_xlabel('Time (ms)');save(fig,'cell')
    metadata['cell']={'header':str(o.find_header(r/'cell/pacing')),'header_sha256':o.sha(o.find_header(r/'cell/pacing')),
                      'protocol':'2000 ms, BCL 500 ms, dt 0.01 ms, output 0.1 ms. No full-state convergence claim.'}
    header=o.find_header(r/'cell/pacing')
    metadata['cell']['field_sha256']={f[0]:o.sha(header.parent/f[0]) for line in header.read_text().splitlines()[1:] if len(f:=line.split())>=4 and f[0].removesuffix('.bin').split('.')[-1] in ('t','Vm','Cai')}
    for key in data:samples['cell_'+key]=data[key][::10]
    rest_path=r/'restitution-wide/upstream/simulation/restout_APD_restitution.dat';rest=o.restitution(rest_path)
    fig,ax=plt.subplots(figsize=(9,5.5),layout='constrained');ax.plot(rest['di_ms'],rest['apd90_ms'],'o-',color='#267d74');ax.set(xlabel='Preceding diastolic interval DI(n−1) (ms)',ylabel='APD(n) at 90% repolarization (ms)',title='Captured S1S2 restitution responses · tenTusscher–Panfilov');ax.spines[['top','right']].set_visible(False);save(fig,'restitution')
    metadata['restitution']={'source':str(rest_path),'sha256':o.sha(rest_path),'measurements':rest,
                             'protocol':json.loads((r/'restitution-wide/study.json').read_text())['parameters'],
                             'limitations':'Three captured premature responses; short pre-pacing does not establish full-state convergence.'}
    samples['restitution_di_ms']=np.array(rest['di_ms']);samples['restitution_apd90_ms']=np.array(rest['apd90_ms'])
    vm=o.find_vm(r/'cv-measure');h,t,v=o.igb(vm);pts=o.find_pts(r/'cv-measure');xyz=np.loadtxt(pts,skiprows=1)
    cross=(v[:-1]<0)&(v[1:]>=0);valid=cross.any(axis=0);index=cross.argmax(axis=0);nodes=np.flatnonzero(valid);i=index[nodes]
    lat=t[i]+(0-v[i,nodes].astype(float))/(v[i+1,nodes].astype(float)-v[i,nodes].astype(float))*(t[i+1]-t[i]);x=xyz[nodes,0]/1000
    fig,ax=plt.subplots(figsize=(9,5.5),layout='constrained');ax.scatter(x,lat,s=18,color='#267d74');ax.set(xlabel='Cable x coordinate (mm)',ylabel='0 mV activation time from recorded Vm (ms)',title='Propagation through a cardiac tissue cable');ax.spines[['top','right']].set_visible(False);save(fig,'cable')
    metadata['cable']={'vm':str(vm),'sha256':o.sha(vm),'mesh':str(pts),'mesh_sha256':o.sha(pts),'limitations':'Activation times are interpolated from spatial output samples.'}
    samples['cable_x_mm']=x;samples['cable_activation_ms']=lat
    vm=r/'niederer/slab/vm.igb';h,t,v=o.igb(vm);xyz=np.loadtxt(o.find_pts(r/'niederer'),skiprows=1)/1000
    at=np.loadtxt(r/'niederer/slab/init_acts_vm_act-thresh.dat')
    fig=plt.figure(figsize=(9,5.5),layout='constrained');ax=fig.add_subplot(projection='3d');points=ax.scatter(*xyz.T,c=at,cmap='cividis',s=8);ax.set(xlabel='x (mm)',ylabel='y (mm)',zlabel='z (mm)',title='3D Niederer tissue slab · simulator activation times');ax.set_box_aspect(np.ptp(xyz,axis=0));fig.colorbar(points,ax=ax,label='Activation time (ms)',shrink=.65);save(fig,'slab')
    metadata['slab']={'vm':str(vm),'sha256':o.sha(vm),'lat_source':str(r/'niederer/slab/init_acts_vm_act-thresh.dat'),'lat_sha256':o.sha(r/'niederer/slab/init_acts_vm_act-thresh.dat'),'protocol':'dx 500 µm, dt 20 µs, 60 ms. Reproduction at one discretization, not a convergence study.'}
    samples['slab_points_mm']=xyz;samples['slab_simulator_activation_ms']=at
    vm=r/'organ-study/simulation/vm.igb';h,t,v=o.igb(vm);xyz=np.loadtxt(Path(mesh_prefix).with_suffix('.pts'),skiprows=1)/1000
    lat=np.loadtxt(r/'organ-study/simulation/init_acts_vm_act-thresh.dat');valid=lat>=0
    rng=np.random.default_rng(42);background=rng.choice(len(xyz),min(18000,len(xyz)),replace=False);active=np.flatnonzero(valid);chosen=rng.choice(active,min(10000,len(active)),replace=False)
    fig=plt.figure(figsize=(9,5.5),layout='constrained');ax=fig.add_subplot(projection='3d');ax.scatter(*xyz[background].T,c='#70847b',s=1,alpha=.25,rasterized=True);points=ax.scatter(*xyz[chosen].T,c=lat[chosen],cmap='plasma',s=3,rasterized=True);ax.set(xlabel='x (mm)',ylabel='y (mm)',zlabel='z (mm)',title='Prepared ventricles · partial activation over 30 ms');ax.set_box_aspect(np.ptp(xyz,axis=0));fig.colorbar(points,ax=ax,label='Simulator activation time (ms)',shrink=.65);save(fig,'organ')
    metadata['organ']={'vm':str(vm),'sha256':o.sha(vm),'mesh_sha256':o.sha(Path(mesh_prefix).with_suffix('.pts')),
      'anatomy_attribution':'Steffen Schuler and Axel Loewe, Biventricular statistical shape model adapted for computer simulations, Zenodo 4419783, CC BY 4.0.',
      'source_vtu_sha256':'c1f426654ed94609a54c2fac4ca70a511a5747cc0edc467d7977fa160f553e0b',
      'limitations':'Coarse biventricular anatomy, isotropic conductivities, placeholder fibers, DrouhardRoberge, 30 ms partial activation. No physiological or clinical validation.',
      'sample_seed':42,'background_node_count':len(background),'active_node_count':len(chosen)}
    samples['organ_background_mm']=xyz[background];samples['organ_active_mm']=xyz[chosen];samples['organ_active_lat_ms']=lat[chosen]
    # A slowed-down voltage animation uses the same fixed sampled anatomy.
    fig=plt.figure(figsize=(6.5,5),layout='constrained');ax=fig.add_subplot(projection='3d');cloud=ax.scatter(*xyz[background].T,c=v[0,background],cmap='cividis',vmin=-90,vmax=40,s=2,rasterized=True);ax.set(xlabel='x (mm)',ylabel='y (mm)',zlabel='z (mm)');ax.set_box_aspect(np.ptp(xyz,axis=0));title=ax.set_title('Ventricular Vm · 0 ms');fig.colorbar(cloud,ax=ax,label='Vm (mV)',shrink=.65)
    def update(frame):cloud.set_array(v[frame,background]);title.set_text(f'Ventricular Vm · {t[frame]:g} ms');return cloud,title
    FuncAnimation(fig,update,frames=len(t),interval=250).save(out/'organ.gif',writer=PillowWriter(fps=4),dpi=110);plt.close(fig)
    metadata['organ']['frame_times_ms']=t.tolist();metadata['organ']['animation']='Recorded spatial frames played at 4 frames/s; playback is slowed down.'
    metadata['versions']={'openCARP':'v20.0','openCARP_commit':'ffce19513ca90235192fff261160f53167921877','carputils_commit':'49bc2a4eabc5efc019aab174142ddf89fda18812','experiments_commit':'885ef12eda22afe5545d4181e3b189923b54b76f'}
    (out/'scientific-provenance.json').write_text(json.dumps(metadata,indent=2)+'\n');np.savez_compressed(out/'plotted-samples.npz',**samples)


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--references',required=True);p.add_argument('--mesh',required=True);p.add_argument('--output',required=True);a=p.parse_args();build_previews(a.references,a.mesh,a.output)
