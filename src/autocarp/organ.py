"""Bounded isotropic pacing demonstration on a prepared anatomical CARP mesh."""
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import time

from autocarp.recipes.cell_to_tissue import build_plan
from autocarp.science import ScienceError,fingerprint,mesh_info


def run_organ(output_dir,parameters,timeout_s):
    defaults={'model':'DrouhardRoberge','duration_ms':30,'dt_us':100,'field_interval_ms':5,
              'conductivity_S_per_m':0.2,'stimulus_depth_mm':6,'coordinate_unit':'um'}
    if set(parameters)-set(defaults)-{'mesh_prefix','initial_state'}:raise ScienceError('Unknown organ parameters')
    p={**defaults,**parameters}
    if p['model']!='DrouhardRoberge':raise ScienceError('This bounded organ demo supports DrouhardRoberge only. No substitute was run.')
    state=None
    if p.get('initial_state'):
        from autocarp.analysis import parse_state_vector
        state=Path(p['initial_state']).resolve()
        model,_=parse_state_vector(state)
        if model!=p['model']:raise ScienceError('Saved-state model differs from the requested organ model; no simulation was run')
    if p['coordinate_unit']!='um':raise ScienceError('Prepared CARP mesh coordinates must be explicitly specified in um')
    for k in ('duration_ms','dt_us','field_interval_ms','conductivity_S_per_m','stimulus_depth_mm'):
        if not isinstance(p[k],(int,float)) or not math.isfinite(p[k]) or p[k]<=0:raise ScienceError(f'{k} must be positive and finite')
    if not math.isfinite(timeout_s) or not 0<timeout_s<=3600:raise ScienceError('Invalid timeout')
    mesh=Path(p.get('mesh_prefix','')).resolve()
    sources={ext:fingerprint(mesh.with_suffix('.'+ext)) for ext in ('pts','elem','lon')}
    geometry=mesh_info(mesh.with_suffix('.pts'),'um')
    output=Path(output_dir).resolve()
    if output.exists():raise ScienceError('Organ output must be a fresh directory')
    identity=build_plan(run_id='organ-environment')
    output.mkdir(parents=True)
    bounds=geometry['bounds_mm'];lo=[b[0]*1000-1 for b in bounds];hi=[b[1]*1000+1 for b in bounds]
    hi[2]=lo[2]+p['stimulus_depth_mm']*1000
    entries={'num_imp_regions':1,'imp_region[0].name':'Ventricles','imp_region[0].im':p['model'],
             'imp_region[0].cellSurfVolRatio':0.14,'imp_region[0].volFrac':1,'num_gregions':1,
             'num_stim':1,'stim[0].elec.geom_type':2,'stim[0].pulse.strength':100,
             'stim[0].ptcl.duration':2,'stim[0].ptcl.start':0,
             'num_LATs':1,'lats[0].measurand':0,'lats[0].all':0,'lats[0].mode':0,
             'lats[0].threshold':0,'lats[0].method':1,'bidomain':0,'pstrat':2,'parab_solve':1,'theta':0.5,
             'spacedt':p['field_interval_ms'],'timedt':10}
    for axis in ('il','it','in','el','et','en'):entries[f'gregion[0].g_{axis}']=p['conductivity_S_per_m']
    for i in range(3):entries[f'stim[0].elec.p0[{i}]']=lo[i];entries[f'stim[0].elec.p1[{i}]']=hi[i]
    if state is not None:
        import shutil
        copied=output/'INIT.sv';shutil.copy2(state,copied)
        entries['imp_region[0].im_sv_init']=str(copied)
    par=output/'organ.par';par.write_text(''.join(f'{key} = {value}\n' for key,value in entries.items()))
    command=[identity['software']['openCARP']['path'],'+F',str(par),'-meshname',str(mesh),
             '-simID',str(output/'simulation'),'-dt',str(p['dt_us']),'-tend',str(p['duration_ms'])]
    manifest={'schema_version':1,'study_id':'organ-pacing','parameters':{**p,'mesh_prefix':str(mesh)},
              'software':identity['software'],'mesh_sources':sources,'resolved_configuration':entries,
              'initial_state_source':fingerprint(state) if state is not None else None,
              'protocol_source':fingerprint(par),'geometry':geometry,'command':command,
              'execution_status':'running','verification_status':'unverified',
              'limitations':['Isotropic research demonstration on prepared anatomy; not physiological validation.',
                             'No anatomical fiber validation. Coarse discretization and a short partial-activation window.']}
    def save():(output/'study.json').write_text(json.dumps(manifest,indent=2)+'\n')
    save();started=time.monotonic()
    with (output/'stdout.log').open('wb') as stdout,(output/'stderr.log').open('wb') as stderr:
        process=subprocess.Popen(command,cwd=output,env={**os.environ,**identity["environment"]},stdout=stdout,stderr=stderr,start_new_session=True)
        try:code=process.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid,signal.SIGTERM)
            try:process.wait(timeout=3)
            except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait()
            code=124
    manifest.update(execution_status='succeeded' if code==0 else 'failed',exit_code=code,duration_s=time.monotonic()-started,
                    artifacts=[str(f.relative_to(output)) for f in sorted(output.rglob('*')) if f.is_file() and f.name!='study.json'])
    save();return {'study_dir':str(output),'manifest':str(output/'study.json'),**manifest}
