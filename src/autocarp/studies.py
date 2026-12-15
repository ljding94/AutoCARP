"""Pinned upstream study execution shared by MCP and CLI.

Execution and output extraction are supported. Independent benchmark/reference
checks establish numerical acceptance; exit zero alone is never that evidence.
"""
from __future__ import annotations
import json
import math
import os
from pathlib import Path
import signal
import sys
import shutil
import subprocess
import time

from autocarp.recipes.cell_to_tissue import build_plan, EXAMPLE_REVISION
from autocarp.science import ScienceError, fingerprint

CATALOG = {
 'organ-pacing': {'scale':'organ','source':None,'defaults':{'model':'DrouhardRoberge','duration_ms':30,'dt_us':100,'field_interval_ms':5,'conductivity_S_per_m':0.2,'stimulus_depth_mm':6,'coordinate_unit':'um','mesh_prefix':'REQUIRED_PREPARED_CARP_MESH'},'flags':{}},
 'cell-pacing': {'scale':'cell', 'source':'01_EP_single_cell/01_basic_bench',
  'defaults':{'model':'tenTusscherPanfilov','duration_ms':2000,'bcl_ms':500},
  'flags':{'model':'--imp','duration_ms':'--duration','bcl_ms':'--bcl'}},
 'apd-restitution': {'scale':'cell', 'source':'01_EP_single_cell/02B_APD_restitution',
  'defaults':{'model':'tenTusscherPanfilov','bcl_ms':500,'prebeats':5,'nbeats':3,'ci_min_ms':300,'ci_max_ms':500,'ci_step_ms':100},
  'flags':{'model':'--imp','bcl_ms':'--BCL','prebeats':'--prebeats','nbeats':'--nbeats','ci_min_ms':'--CI0','ci_max_ms':'--CI1','ci_step_ms':'--CIinc'}},
 'conduction-velocity': {'scale':'tissue-cable','source':'02_EP_tissue/03A_study_prep_tuneCV',
  'defaults':{'model':'tenTusscherPanfilov','resolution_um':200,'velocity_m_per_s':0.6,'converge':0},
  'flags':{'model':'--model','resolution_um':'--resolution','velocity_m_per_s':'--velocity','converge':'--converge'}},
 'niederer': {'scale':'tissue-3d','source':'02_EP_tissue/03G_study_resolution',
  'defaults':{'dx_um':500,'dt_us':20,'duration_ms':60},
  'flags':{'dx_um':'--dx','dt_us':'--dt','duration_ms':'--tend'}},
}


def catalog():
    return [{ 'study_id':key, 'scale':item['scale'], 'defaults':item['defaults'],
              'upstream_revision':EXAMPLE_REVISION if item['source'] else None,
              'verification':'Execution and raw extraction. Numerical acceptance requires an independently specified reference.'}
            for key,item in CATALOG.items()]


def tree_hashes(root):
    return {str(p.relative_to(root)):fingerprint(p)['sha256'] for p in sorted(Path(root).rglob('*')) if p.is_file()}


def run_study(study_id, output_dir, parameters=None, timeout_s=300):
    if study_id not in CATALOG:
        raise ScienceError(f'Unsupported study {study_id!r}; choose one of {list(CATALOG)}. No substitute was run.')
    if study_id=='organ-pacing':
        from autocarp.organ import run_organ
        return run_organ(output_dir,parameters or {},timeout_s)
    config = CATALOG[study_id]
    parameters = parameters or {}
    if set(parameters)-set(config['defaults']):
        raise ScienceError(f'Unknown study parameters: {sorted(set(parameters)-set(config["defaults"]))}')
    resolved = {**config['defaults'],**parameters}
    for key,value in resolved.items():
        if key=='model':
            if value not in ('tenTusscherPanfilov','DrouhardRoberge'):
                raise ScienceError('This study supports tenTusscherPanfilov and DrouhardRoberge. No substitute was run.')
        elif isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0 or (value==0 and key!='converge'):
            raise ScienceError(f'{key} must be a finite positive number')
    if 'converge' in resolved and resolved['converge'] not in (0,1):
        raise ScienceError('converge must be 0 or 1')
    if any(key in resolved and (int(resolved[key])!=resolved[key] or resolved[key]>10000) for key in ('prebeats','nbeats')):
        raise ScienceError('Beat counts must be integers no greater than 10000')
    if 'ci_min_ms' in resolved and resolved['ci_min_ms']>resolved['ci_max_ms']:
        raise ScienceError('Minimum coupling interval exceeds maximum')
    if not math.isfinite(timeout_s) or not 0<timeout_s<=3600:
        raise ScienceError('Timeout must be in (0, 3600] seconds')
    output = Path(output_dir).resolve()
    if output.exists():
        raise ScienceError('Study output must be a fresh directory; existing evidence is preserved')
    # Reuse pinned simulator/carputils identity checks from the existing core.
    identity = build_plan(run_id='study-environment')
    root = Path(os.environ['AUTOCARP_OPENCARP_ROOT'])/'share/examples'
    source = root/config['source']
    pins = json.loads((Path(__file__).parent/'resources/study-sources.json').read_text())
    files = {name:sha for name,sha in pins.items() if Path(name).parent.as_posix()==config['source']}
    for name,sha in files.items():
        if fingerprint(root/name)['sha256']!=sha:
            raise ScienceError(f'Upstream source differs from pinned revision: {name}')
    output.mkdir(parents=True)
    upstream = output/'upstream';upstream.mkdir()
    for name in files:shutil.copy2(root/name,upstream/Path(name).name)
    adaptations=[]
    if study_id=='conduction-velocity' and sys.platform=='darwin':
        script=upstream/'run.py'
        text=script.read_text()
        text=text.replace('cmd = [settings.execs.TUNECV,','cmd = [sys.executable, settings.execs.TUNECV,')
        script.write_text('import sys\n'+text)
        adaptations.append('Invoke nested tuneCV with the configured Python directly to preserve macOS dynamic-library environment across shebang launch.')
    python = identity['software']['carputils']['python']
    command = [python,str(upstream/'run.py'),'--ID','simulation']
    for key,value in resolved.items():
        # argparse type=bool treats the string '0' as True upstream.
        if key=='converge' and value==0:continue
        rendered=str(int(value)) if isinstance(value,float) and value.is_integer() else str(value)
        command += [config['flags'][key],rendered]
    env = {**os.environ,**identity["environment"]}
    simulator_root = Path(identity['software']['openCARP']['path']).parent.parent
    env['PATH'] = os.pathsep.join((str(simulator_root/'bin'),str(Path(python).parent),env.get('PATH','')))
    started=time.time()
    manifest={'schema_version':1,'study_id':study_id,'upstream_revision':EXAMPLE_REVISION,
              'source_fingerprints':files,'software':identity['software'],
              'adaptations':adaptations,'executed_run_py':fingerprint(upstream/'run.py'),
              'parameters':resolved,'command':command,'execution_status':'running',
              'verification_status':'unverified','started_at_unix':started}
    def save(): (output/'study.json').write_text(json.dumps(manifest,indent=2)+'\n')
    save()
    with (output/'stdout.log').open('wb') as stdout,(output/'stderr.log').open('wb') as stderr:
        try:
            process=subprocess.Popen(command,cwd=upstream,env=env,stdout=stdout,stderr=stderr,start_new_session=True)
            code=process.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid,signal.SIGTERM)
            try:process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid,signal.SIGKILL);process.wait()
            code=124
    manifest.update(execution_status='succeeded' if code==0 else 'failed',exit_code=code,
                    duration_s=time.time()-started,
                    artifacts=[str(p.relative_to(output)) for p in sorted(output.rglob('*')) if p.is_file() and p.name!='study.json'])
    save()
    return {'study_dir':str(output),'manifest':str(output/'study.json'),**manifest}


def replay_study(original_dir, output_dir, timeout_s=300):
    original=Path(original_dir).resolve()
    saved=json.loads((original/'study.json').read_text())
    before=tree_hashes(original)
    result=run_study(saved['study_id'],output_dir,saved['parameters'],timeout_s)
    result['original_preserved']=before==tree_hashes(original)
    result['replay_of']=str(original)
    result['original_hashes_before']=before
    result['original_hashes_after']=tree_hashes(original)
    path=Path(output_dir)/'replay-evidence.json';path.write_text(json.dumps(result,indent=2)+'\n')
    return result
