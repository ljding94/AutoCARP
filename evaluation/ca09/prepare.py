"""Reproduce reference studies through pinned upstream entry points.

This is evaluator preparation, outside timed agent sessions. It deliberately
does not call the AutoCARP study runner or scientific measurement functions.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request

import numpy as np

VTU_SHA='c1f426654ed94609a54c2fac4ca70a511a5747cc0edc467d7977fa160f553e0b'
SOURCE_URL='https://zenodo.org/records/4419783/files/heart_vol.vtu?download=1'
REPO=Path(__file__).resolve().parents[2]


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def write(path,value):Path(path).write_text(json.dumps(value,indent=2)+'\n')


def prepare_mesh(directory):
    """Download the licensed source and explicitly convert millimetres to um."""
    import meshio
    root=Path(directory).resolve()
    if root.exists():raise ValueError('Mesh preparation requires a fresh directory')
    root.mkdir(parents=True);source=root/'heart_vol.vtu'
    urllib.request.urlretrieve(SOURCE_URL,source)
    if sha(source)!=VTU_SHA:raise ValueError('Public anatomical input hash differs')
    mesh=meshio.read(source);points=np.asarray(mesh.points);cells=mesh.get_cells_type('tetra')
    if points.shape!=(478820,3) or cells.shape!=(2555157,4):raise ValueError('Unexpected anatomical mesh dimensions')
    prefix=root/'heart'
    np.savetxt(prefix.with_suffix('.pts'),points*1000,fmt='%.9f',header=str(len(points)),comments='')
    with prefix.with_suffix('.elem').open('w') as f:
        f.write(str(len(cells))+'\n')
        for a,b,c,d in cells:f.write(f'Tt {a} {b} {c} {d} 1\n')
    with prefix.with_suffix('.lon').open('w') as f:
        f.write('1\n');f.write('1 0 0\n'*len(cells))
    write(root/'conversion.json',{'points':len(points),'elements':len(cells),'source_coordinate_unit':'mm',
        'output_coordinate_unit':'um','scale':1000,'source_sha256':VTU_SHA,
        'fibers':'Uniform x-axis placeholders. Isotropic conductivity only; anatomical fibers are not supplied.',
        'source_url':SOURCE_URL,'license':'CC BY 4.0','authors':['Steffen Schuler','Axel Loewe'],
        'conversion':'meshio tetrahedra, unchanged connectivity, region tag 1; coordinates multiplied by 1000.',
        'files':{p.name:sha(p) for p in root.glob('heart.*')}})
    return prefix


def environment():
    root=Path(os.environ['AUTOCARP_OPENCARP_ROOT']).resolve()
    # Resolving the interpreter symlink would escape the configured venv.
    python=Path(os.environ['AUTOCARP_CARPUTILS_PYTHON']).absolute()
    env={**os.environ,'DYLD_LIBRARY_PATH':f'{root}/lib/petsc/lib:{root}/lib/sundials/lib',
         'PATH':f'{root}/bin:{python.parent}:'+os.environ.get('PATH','')}
    return root,python,env


def software_identity():
    root,python,env=environment()
    raw=subprocess.check_output([root/'bin/openCARP','-buildinfo'],env=env,text=True)
    wanted={'GIT hash','GIT tag','real precision','local index bits','global index bits'}
    build={m[1]:m[2] for line in raw.splitlines() if (m:=re.match(r'\*\*\*\s*([^:]+):\s*(.*?)\s*$',line)) and m[1] in wanted}
    if build.get('GIT hash')!='ffce19513ca90235192fff261160f53167921877':raise ValueError('Pinned openCARP build required')
    package=Path(subprocess.check_output([python,'-c','import carputils;print(carputils.__file__)'],env=env,text=True).strip())
    files={'init':package,'tools':package.parent/'tools.py'}
    hashes={name:sha(path) for name,path in files.items()}
    if hashes!={'init':'58379e92280b118633455c446f9ff8279bcc2892a7fd9d18a8107fbb724ec4d4',
                'tools':'59817d104bb74befed05f7cbf1f88abb0bf30f8e2b7489e93d291565b2389e63'}:raise ValueError('Pinned carputils required')
    return {'openCARP':{'release':'v20.0','build':build,'sha256':sha(root/'bin/openCARP')},
        'bench_sha256':sha(root/'bin/bench'),'carputils':{'commit':'49bc2a4eabc5efc019aab174142ddf89fda18812',
        'python':str(python),'file_hashes':hashes},'settings_sha256':sha(os.environ['AUTOCARP_CARPUTILS_SETTINGS'])}


def execute(command,cwd,env,manifest):
    started=time.time()
    with (cwd/'stdout.log').open('wb') as out,(cwd/'stderr.log').open('wb') as err:
        result=subprocess.run(list(map(str,command)),cwd=cwd,env=env,stdout=out,stderr=err,timeout=900)
    manifest.update(command=list(map(str,command)),exit_code=result.returncode,duration_s=time.time()-started)
    write(cwd/'study.json',manifest)
    result.check_returncode()


def upstream(output,source,args,run_id='simulation'):
    root,python,env=environment();output=Path(output);output.mkdir(parents=True)
    copied=output/'upstream';copied.mkdir()
    pins=json.loads((REPO/'src/autocarp/resources/study-sources.json').read_text())
    selected={name:value for name,value in pins.items() if Path(name).parent.as_posix()==source}
    if not selected:raise ValueError('No pinned upstream source')
    for name,expected in selected.items():
        src=root/'share/examples'/name
        if sha(src)!=expected:raise ValueError(f'Upstream source hash differs: {name}')
        shutil.copy2(src,copied/Path(name).name)
    adaptations=[]
    if source.endswith('03A_study_prep_tuneCV') and sys.platform=='darwin':
        p=copied/'run.py';p.write_text('import sys\n'+p.read_text().replace('cmd = [settings.execs.TUNECV,','cmd = [sys.executable, settings.execs.TUNECV,'))
        adaptations.append('Nested tuneCV invoked with configured Python to preserve DYLD on macOS.')
    manifest={'preparation':'Direct pinned upstream experiment, outside agent timing.',
        'upstream_revision':'885ef12eda22afe5545d4181e3b189923b54b76f','source_fingerprints':selected,
        'adaptations':adaptations,'parameters':dict(zip(args[::2],args[1::2]))}
    # Keep run.py's cwd-dependent support files alongside the script.
    execute([python,copied/'run.py','--ID',run_id,*args],copied,env,manifest)
    shutil.copy2(copied/'study.json',output/'study.json')


def organ(output,mesh,state=None):
    root,python,env=environment();output=Path(output);output.mkdir(parents=True)
    points=np.loadtxt(Path(mesh).with_suffix('.pts'),skiprows=1)
    lo=points.min(axis=0)-1;hi=points.max(axis=0)+1;hi[2]=lo[2]+6000
    entries={'num_imp_regions':1,'imp_region[0].name':'Ventricles','imp_region[0].im':'DrouhardRoberge',
        'imp_region[0].cellSurfVolRatio':.14,'imp_region[0].volFrac':1,'num_gregions':1,'num_stim':1,
        'stim[0].elec.geom_type':2,'stim[0].pulse.strength':100,'stim[0].ptcl.duration':2,'stim[0].ptcl.start':0,
        'num_LATs':1,'lats[0].measurand':0,'lats[0].all':0,'lats[0].mode':0,'lats[0].threshold':0,'lats[0].method':1,
        'bidomain':0,'pstrat':2,'parab_solve':1,'theta':.5,'spacedt':5,'timedt':10}
    for axis in ('il','it','in','el','et','en'):entries[f'gregion[0].g_{axis}']=.2
    for i in range(3):entries[f'stim[0].elec.p0[{i}]']=float(lo[i]);entries[f'stim[0].elec.p1[{i}]']=float(hi[i])
    if state:
        shutil.copy2(state,output/'INIT.sv');entries['imp_region[0].im_sv_init']=str(output/'INIT.sv')
    par=output/'organ.par';par.write_text(''.join(f'{k} = {v}\n' for k,v in entries.items()))
    execute([root/'bin/openCARP','+F',par,'-meshname',mesh,'-simID',output/'simulation','-dt','100','-tend','30'],output,env,
        {'preparation':'Direct openCARP +F prepared isotropic research demonstration.',
         'parameters':{'model':'DrouhardRoberge','duration_ms':30,'dt_us':100,'field_interval_ms':5},
         'resolved_configuration':entries,'mesh_sources':{ext:sha(Path(mesh).with_suffix('.'+ext)) for ext in ('pts','elem','lon')},
         'limitations':'Coarse isotropic anatomy with placeholder fibers, short partial activation; no physiological validation.'})


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True);p.add_argument('--mesh',help='Existing prepared CARP prefix in um')
    p.add_argument('--download-mesh',help='Fresh data/local directory for the public licensed anatomy')
    a=p.parse_args();r=Path(a.output).resolve()
    if r.exists():p.error('Use a fresh reference output directory')
    if bool(a.mesh)==bool(a.download_mesh):p.error('Choose --mesh or --download-mesh')
    mesh=prepare_mesh(a.download_mesh) if a.download_mesh else Path(a.mesh).resolve()
    identity=software_identity();r.mkdir(parents=True)
    basic='01_EP_single_cell/01_basic_bench'
    upstream(r/'cell',basic,['--imp','tenTusscherPanfilov','--duration','2000','--bcl','500'],'pacing')
    (r/'cell/pacing').symlink_to(r/'cell/upstream/pacing',target_is_directory=True)
    upstream(r/'cell-heldout',basic,['--imp','tenTusscherPanfilov','--duration','1600','--bcl','400'])
    upstream(r/'restitution-wide','01_EP_single_cell/02B_APD_restitution',['--imp','tenTusscherPanfilov','--BCL','600','--prebeats','5','--nbeats','3','--CI0','400','--CI1','600','--CIinc','50'])
    for name,flags in (('cv-measure',['--velocity','.6']),('cv-tune',['--velocity','.55','--converge','1'])):
        upstream(r/name,'02_EP_tissue/03A_study_prep_tuneCV',['--model','tenTusscherPanfilov','--resolution','200',*flags])
    upstream(r/'niederer','02_EP_tissue/03G_study_resolution',['--dx','500','--dt','20','--tend','60'],'slab')
    # Suite/preview paths retain the historical direct-upstream slab layout.
    (r/'niederer/slab').symlink_to(r/'niederer/upstream/slab',target_is_directory=True)
    organ(r/'organ-study',mesh)
    upstream(r/'chain-cell',basic,['--imp','DrouhardRoberge','--duration','1000','--bcl','500'])
    state=next((r/'chain-cell').rglob('*.sv'));organ(r/'chain-organ',mesh,state)
    write(r/'preparation.json',{'mesh_prefix':str(mesh),'reference_root':str(r),'software':identity,'method':'Direct upstream commands, independent NumPy measurements in suite.py.',
        'note':'Provide a separate raw sheet IGB via benchmark --sheet (the original pinned cell-to-tissue recipe produces one).',
        'artifacts':{str(f.relative_to(r)):sha(f) for f in r.rglob('*') if f.is_file() and not f.is_symlink()}})
    print(r)


if __name__=='__main__':main()
