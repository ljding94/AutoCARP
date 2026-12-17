"""Recover publication and outstanding controls without rerunning primary agents."""
import argparse
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import subprocess
import time
from evaluation.expanded.run import sha,write,Availability,endpoint_for
from evaluation.expanded.publish import publish
from evaluation.remote.campaign import runtime_identity


def primary_fingerprints(primary):
    """Bind the complete frozen scientific/agent archive, excluding derived visuals."""
    root=Path(primary);selected=[]
    for p in root.rglob('*'):
        if not p.is_file() or p.is_symlink():continue
        relative=p.relative_to(root)
        if relative.parts[0] in ('visualizations','config'):continue
        if '.git' in relative.parts or '__pycache__' in relative.parts:continue
        selected.append(p)
    return {str(p.relative_to(root)):sha(p) for p in sorted(selected)}


def finalize(campaign,spec_file,output):
    root=Path(campaign).resolve();out=Path(output).resolve();out.mkdir(parents=True,exist_ok=False)
    primary=root/'primary';summary=json.loads((primary/'summary.json').read_text())
    if len(summary['cases'])!=108:raise ValueError('Recovery requires all 108 retained primary attempts')
    if any((root/f'controls-{n}').exists() for n in (1,2,3)):raise ValueError('Original controls exist; reconcile before running any new control')
    spec=json.loads(Path(spec_file).read_text());identity=runtime_identity(spec)
    if identity!=summary['protocol']['runtime_identity']:raise ValueError('Candidate changed since primary cohort')
    if not json.loads((primary/'input-integrity.json').read_text())['passed']:raise ValueError('Primary input integrity did not pass')
    source=Path(__file__).resolve().parents[2]
    for name in ('design.py','catalog.py','run.py','verify.py'):
        frozen=subprocess.check_output(['git','show',summary['protocol']['evaluator_commit']+':evaluation/expanded/'+name],cwd=source)
        if frozen!=(Path(__file__).with_name(name)).read_bytes():raise ValueError('Frozen scoring code differs: '+name)
    before=primary_fingerprints(primary);write(out/'primary-before.json',before)
    write(out/'original-progress.json',json.loads((root/'public/progress.json').read_text()))
    env=os.environ|spec['mcp_server']['env'];env['PATH']=os.pathsep.join(spec['host_bin_dirs'])+':'+os.environ.get('PATH','/usr/bin:/bin')
    def progress(phase,completed,planned):
        write(root/'public/progress.json',{'state':'postprocessing','phase':phase,'primary_completed':108,'primary_planned':108,'completed_in_phase':completed,'planned_in_phase':planned,'updated_utc':datetime.now(timezone.utc).isoformat(),'recovery_root':str(out),'original_publication_failure_preserved':True,'primary_reruns':0,'regrading':False,'human_review':'pending'})
    try:
        progress('recovering-publication',108,108)
        recovered=out/'comparison';result=publish(primary,recovered)
        after=primary_fingerprints(primary)
        if before!=after:raise RuntimeError('Publication changed the primary archive')
        if (root/'public/comparison').exists():(root/'public/comparison').rename(out/'partial-publication-preserved')
        recovered.rename(root/'public/comparison');result['path']=str(root/'public/comparison');write(out/'publication.json',result)
        availability=Availability(endpoint_for(spec),out/'availability.json');controls=[]
        for trial in (1,2,3):
            availability.wait();progress('separate-controls',(trial-1)*3,9);folder=out/f'controls-{trial}'
            with (out/f'controls-{trial}.private.log').open('wb') as log:
                done=subprocess.run([spec['mcp_server']['env']['AUTOCARP_CARPUTILS_PYTHON'],'-m','evaluation.ca09.controls','--spec',str(spec_file),'--output',str(folder),'--hosts','pi','--timeout','120'],cwd=source,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=450)
            if done.returncode:raise RuntimeError('Separate controls interrupted; primary report remains available')
            controls.extend({**c,'control_repetition':trial} for c in json.loads((folder/'summary.json').read_text())['cases'])
            write(root/'public/controls-summary.json',{'scope':'Nine AutoCARP-only scope/error controls; excluded from 108 primary attempts','planned':9,'recorded':len(controls),'cases':controls})
        unchanged=before==primary_fingerprints(primary)
        if not unchanged:raise RuntimeError('Primary archive changed during finalization')
        report={'state':'complete_awaiting_human_review','primary_attempts':108,'control_attempts':len(controls),'controls_passed':sum(c['passed'] for c in controls),'primary_archive_unchanged':True,'primary_reruns':0,'regrading':False,'publication':result,'original_failure':str(root/'failure.json'),'recovery_source':subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip(),'completed_utc':datetime.now(timezone.utc).isoformat()}
        write(out/'completion.json',report);progress('complete',108,108)
        status=json.loads((root/'public/progress.json').read_text());status.update(state=report['state'],control_attempts=len(controls),controls_passed=report['controls_passed'],primary_report_ready=True);write(root/'public/progress.json',status)
        print(json.dumps(report),flush=True)
    except Exception as error:
        unchanged=before==primary_fingerprints(primary)
        write(out/'failure.json',{'error':type(error).__name__+': '+str(error)[:900],'primary_archive_unchanged':unchanged,'primary_reruns':0,'regrading':False})
        progress('finalization-blocked',108,108);raise


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('campaign','spec','output'):p.add_argument('--'+name,required=True)
    a=p.parse_args();finalize(a.campaign,a.spec,a.output)
