"""Four-attempt product development gate, never a comparative efficacy estimate."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from evaluation.expanded.run import sha,write
from evaluation.multimodel.campaign import FROZEN_CA18
from evaluation.multimodel.run import run

TASK_IDS=('cell-475','trace-real-window')


def development_tasks(tasks):
    selected=[]
    for task_id in TASK_IDS:
        matches=[t for t in tasks if t['id']==task_id]
        if len(matches)!=1:raise ValueError('Expected one frozen task: '+task_id)
        selected.append(matches[0])
    return selected


def feature_call_observed(calls,task_id):
    """Separate adoption observation; never alter the scientific verdict."""
    target='export' if task_id=='cell-475' else 'recording-bundle'
    for call in calls:
        args=call.get('args',{});name=call.get('name','')
        if isinstance(args,str):
            try:args=json.loads(args)
            except ValueError:continue
        if not isinstance(args,dict):continue
        params=args.get('params',args)
        if isinstance(params,dict):
            if name.endswith('__analyze_recording') and target=='recording-bundle' and params.get('recording_path'):return True
            if name.endswith('__complete_study'):
                if target=='export' and params.get('study_id')=='cell-pacing' and not params.get('recording_path'):return True
                if target=='recording-bundle' and params.get('recording_path') and not params.get('study_id'):return True
            if target=='export' and 'manage_workflow' in name and params.get('action')=='export':return True
            if target=='recording-bundle' and 'analyze_output' in name and params.get('operation')==target:return True
        command=args.get('command','')
        if name=='bash' and isinstance(command,str):
            if re.search(r'\bautocarp\s+complete\b',command):return True
            if re.search(r'\bworkflow\s+export\b' if target=='export' else r'\brecording-bundle\b',command):return True
    return False


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('root','spec','source-summary','core-gate'):parser.add_argument('--'+name,required=True)
    args=parser.parse_args();source=Path(__file__).resolve().parents[2];root=Path(args.root).resolve();root.mkdir(parents=True,exist_ok=False)
    phase='preflight';model=None
    def status(state='running',**extra):write(root/'status.json',{'state':state,'phase':phase,'model':model,**extra})
    status()
    try:
        raw=Path(args.source_summary).read_bytes();digest=hashlib.sha256(raw).hexdigest();frozen=json.loads(raw)
        if digest!=FROZEN_CA18:raise ValueError('Use the exact complete frozen CA-18 source')
        tasks=development_tasks(frozen['protocol']['tasks'])
        for rel in ('evaluation/reliability/verify.py','evaluation/reliability/registry.py','evaluation/reliability/contract.py'):
            expected=[h for p,h in frozen['protocol']['evaluator_source_sha256'].items() if p.endswith('/'+rel)]
            if len(expected)!=1 or sha(source/rel)!=expected[0]:raise ValueError('Frozen primary grader/contract changed: '+rel)
        if subprocess.check_output(['git','status','--porcelain'],cwd=source,text=True).strip():raise ValueError('Use a clean committed source checkout')
        private=json.loads(Path(args.spec).read_text());profiles=private['model_profiles'];candidate=private['variants']['revised_plugin']
        if len(profiles)!=2 or {p['key'] for p in profiles}!={'ergo','gemma31b'}:raise ValueError('This gate requires Ergo and Gemma 4 31B')
        gate=json.loads(Path(args.core_gate).read_text())
        if gate.get('passed') is not True or gate.get('wheel_sha256')!=sha(candidate['wheel']):raise ValueError('Core wheel must match the real artifact gate')
        # runtime_identity in run additionally checks every installed core file
        # against the declared candidate commit. Skills are independently frozen.
        write(root/'plan.json',{'scope':'Known-task four-attempt development/adoption gate, not a native comparison or generalization estimate',
            'tasks':list(TASK_IDS),'models':[p['key'] for p in profiles],'arms':['revised_plugin'],'planned_attempts':4,'trials':1,
            'source_ca18_summary_sha256':digest,'candidate_commit':candidate['source_commit'],'core_gate_commit':gate['candidate_commit'],
            'core_wheel_sha256':gate['wheel_sha256'],'evaluator_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip(),
            'task_budgets_s':{t['id']:t['seconds'] for t in tasks},'max_tools':120,'automatic_case_retries':False,'manual_case_assistance':False,
            'primary_checks':'Unchanged frozen scientific/contract checks, execution gates and input preservation.',
            'adoption_gate':'Separately require an observed workflow-export call for cell and recording-bundle call for provided data; a call does not override numerical failure.',
            'expansion_policy':'Finish and inspect all four attempts before a small breadth check. No automatic 108-attempt launch.',
            'availability_wait_s_per_model':60,'monetary_cost':'Unknown without sourced prices; client zero prices are not actual compute cost.'})
        env=os.environ|private['common']['mcp_server']['env'];env['PATH']=str(Path(candidate['command']).parent)+':'+':'.join(private['common']['host_bin_dirs'])+':'+env.get('PATH','/usr/bin:/bin')
        env.update(PYTHONPATH=str(source/'src'),AUTOCARP_INTEGRATION='1',AUTOCARP_MCP_INTEGRATION='1',AUTOCARP_MCP_COMMAND=candidate['command']+' -m autocarp.mcp_server',AUTOCARP_MCP_CWD=str(source),AUTOCARP_CLI_CWD=str(source),AUTOCARP_CA05_EVIDENCE_DIR=str(root/'integration-evidence'))
        with (root/'required-tests.log').open('wb') as log:
            check=subprocess.run([candidate['command'],'-m','unittest','discover','-s','tests','-v'],cwd=source,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=600)
        if check.returncode:raise RuntimeError('Required regression suite failed before agents')
        records=[]
        for profile in profiles:
            model=profile['key'];phase='development-attempts';status(completed=len(records),planned=4)
            spec=json.loads(json.dumps(private['common']));spec.update(source_commit=candidate['source_commit'],wheel=candidate['wheel'],skill_source=candidate['skill_source'])
            spec['mcp_server']['command']=candidate['command'];spec['pi']['models']=profile['config'];spec['model_selection']=profile['selection']
            model_root=root/model
            summary=run(model_root,{'revised_plugin':spec},tasks,digest,arms=('revised_plugin',),availability_budget_s=60,
                progress=lambda m,c,n,t,a:status(completed=len(records)+c,planned=4,task=t,arm=a))
            for case in summary['cases']:
                calls=json.loads((model_root/case['case_path']/'tool-calls.json').read_text())
                records.append({k:case[k] for k in ('task_id','passed','failure_class','checks','duration_s','tool_calls','usage','usage_coverage')}|{'model':model,'helper_call_observed':feature_call_observed(calls,case['task_id']),'case_path':model+'/'+case['case_path']})
            write(root/'development-results.json',{'records':records,'complete':len(records)==4,'gate_passed':len(records)==4 and all(c['passed'] and c['helper_call_observed'] for c in records),'comparative_efficacy_claim':False})
        phase='complete';status('complete_awaiting_review',completed=4,planned=4,gate_passed=all(c['passed'] and c['helper_call_observed'] for c in records),automatic_expansion=False)
    except Exception as error:
        status('infrastructure_blocked',error=type(error).__name__+': '+str(error)[:500],partial_attempts_preserved=True);raise


if __name__=='__main__':main()
