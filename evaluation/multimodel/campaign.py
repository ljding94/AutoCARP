"""Unattended, sequential Ergo/Gemma matched development. No task/score changes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from evaluation.expanded.run import write,sha
from evaluation.multimodel.models import selection
from evaluation.multimodel.run import run,ARMS
from evaluation.reliability.audit_metadata import allow_extra_metadata
from evaluation.reliability.verify import grade

FROZEN_CA18='6086e65b03b09c50cec1f4beb8d2c268785afc30290d77d0f7c2f48f398e2fd7'


def secondary_audit(root,summary):
    """Declared before development runs; never substitute for primary verdicts."""
    before=sha(root/'summary.json');tasks={t['id']:t for t in summary['protocol']['tasks']};records=[]
    for case in summary['cases']:
        with allow_extra_metadata() as ignored:result=grade(tasks[case['task_id']],root/case['case_path']/'workspace')
        lifecycle={k:case['checks'][k] for k in ('project_isolation_selftest','agent_finished','no_live_case_processes','valid_timing','inputs_unchanged')}
        records.append({'case_path':case['case_path'],'arm':case['arm'],'primary_passed':case['passed'],'metadata_tolerant_passed':result['passed'] and all(v is True for v in lifecycle.values()),'science_deliverable_checks':result['checks'],'recorded_execution_checks':lifecycle,'ignored_metadata':ignored,'primary_verdict_changed':False})
    if sha(root/'summary.json')!=before:raise RuntimeError('Primary results changed during separate audit')
    out={'scope':'Predeclared secondary metadata-rule sensitivity, never a primary-score substitution','primary_summary_sha256':before,'primary_verdicts_changed':False,'records':records,
         'totals':{a:{'passed':sum(c['metadata_tolerant_passed'] for c in records if c['arm']==a),'total':sum(c['arm']==a for c in records)} for a in ARMS}}
    write(root/'secondary-metadata-audit.json',out)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('root','spec','source-summary','gate'):p.add_argument('--'+key,required=True)
    args=p.parse_args();source=Path(__file__).resolve().parents[2];root=Path(args.root).resolve();root.mkdir(parents=True,exist_ok=False)
    private=json.loads(Path(args.spec).read_text());original=Path(args.source_summary).read_bytes();digest=hashlib.sha256(original).hexdigest();frozen=json.loads(original)
    phase='preflight';active_model=None
    def status(state='running',**kw):write(root/'status.json',{'state':state,'phase':phase,'model':active_model,**kw})
    try:
        if digest!=FROZEN_CA18 or len(frozen['cases'])!=108 or len(frozen['protocol']['tasks'])!=18:raise ValueError('Use the exact complete frozen CA-18 cohort and task descriptors')
        for rel in ('evaluation/reliability/verify.py','evaluation/reliability/registry.py','evaluation/reliability/contract.py'):
            recorded=[h for path,h in frozen['protocol']['evaluator_source_sha256'].items() if path.endswith('/'+rel)]
            if len(recorded)!=1 or sha(source/rel)!=recorded[0]:raise ValueError('Primary grader/registry/contract differs from frozen CA-18: '+rel)
        if subprocess.check_output(['git','status','--porcelain'],cwd=source,text=True).strip():raise ValueError('Use a clean committed evaluator checkout')
        profiles=private['model_profiles']
        if len(profiles)!=2 or {x['key'] for x in profiles}!={'ergo','gemma31b'}:raise ValueError('Development is fixed to Ergo and Gemma4 31B')
        gate=json.loads(Path(args.gate).read_text());candidate=private['variants']['revised_plugin']
        if gate.get('passed') is not True or gate.get('candidate_commit')!=candidate['source_commit'] or gate.get('wheel_sha256')!=sha(candidate['wheel']):raise ValueError('Real artifact gate does not bind the revised candidate')
        write(root/'real-artifact-gate.json',gate)
        write(root/'plan.json',{'work_item':'CA-19','scope':'Known fixed hard tasks used for development, not held-out validation',
            'source_ca18_summary_sha256':digest,'frozen_task_descriptor_sha256':hashlib.sha256(json.dumps(frozen['protocol']['tasks'],sort_keys=True).encode()).hexdigest(),
            'models':[x['key'] for x in profiles],'arms':list(ARMS),'tasks':18,'trials_per_model_arm':1,'planned_attempts':108,'per_model_arm_denominator':18,
            'target_revised_passes_per_model':15,'evaluator_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip(),
            'variant_commits':{k:v['source_commit'] for k,v in private['variants'].items()},'primary_grader_sha256':sha(source/'evaluation/reliability/verify.py'),'registry_sha256':sha(source/'evaluation/reliability/registry.py'),
            'model_configuration_sha256':{x['key']:sha(x['config']) for x in profiles},'automatic_retries':False,'manual_assistance':False,
            'secondary_audit':'Predeclared ignore-extra-metadata sensitivity only, all other scientific/execution gates retained. Primary unchanged.',
            'monetary_cost':'Unknown without sourced local pricing; no zero-dollar inference from client metadata.',
            'final_experiment_scope':'All eligible available local coding models after current product development; do not choose only successful models.'})
        status()
        env=os.environ|private['common']['mcp_server']['env'];env['PATH']=str(Path(candidate['command']).parent)+':'+':'.join(private['common']['host_bin_dirs'])+':'+env.get('PATH','/usr/bin:/bin')
        env.update(PYTHONPATH=str(source/'src'),AUTOCARP_INTEGRATION='1',AUTOCARP_MCP_INTEGRATION='1',AUTOCARP_MCP_COMMAND=candidate['command']+' -m autocarp.mcp_server',AUTOCARP_MCP_CWD=str(source),AUTOCARP_CLI_CWD=str(source),AUTOCARP_CA05_EVIDENCE_DIR=str(root/'integration-evidence'))
        with (root/'required-tests.log').open('wb') as log:
            tests=subprocess.run([candidate['command'],'-m','unittest','discover','-s','tests','-v'],cwd=source,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=600)
        if tests.returncode:raise RuntimeError('Required Spark suite failed before any agent attempt')
        completed_models=[]
        for profile in profiles:
            active_model=profile['key'];phase='matched-attempts';status(completed_models=completed_models)
            variants={}
            for arm in ARMS:
                s=json.loads(json.dumps(private['common']));variant=private['variants']['revised_plugin' if arm=='native' else arm]
                s.update(source_commit=variant['source_commit'],wheel=variant['wheel'],skill_source=variant['skill_source'])
                s['mcp_server']['command']=variant['command'];s['pi']['models']=profile['config'];s['model_selection']=profile['selection'];variants[arm]=s
            # Same tasks, original per-task budgets, prompt text, numerical
            # references and grader. Only arm/plugin and selected model vary.
            model_root=root/profile['key'];summary=run(model_root,variants,frozen['protocol']['tasks'],digest,trials=1,
                progress=lambda model,c,n,t,a:status(completed_models=completed_models,completed_in_model=c,planned_in_model=n,task=t,arm=a))
            phase='secondary-audit';status(completed_models=completed_models);secondary_audit(model_root,summary)
            completed_models.append(profile['key']);write(root/'completed-models.json',completed_models)
        phase='complete';status('complete_awaiting_review',completed_models=completed_models,primary_attempts=108)
    except Exception as error:
        status('infrastructure_blocked',error=type(error).__name__+': '+str(error)[:700],partial_attempts_preserved=True);raise


if __name__=='__main__':main()
