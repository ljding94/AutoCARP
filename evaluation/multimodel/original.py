"""Small development loop on the exact original CA-16 answer.json benchmark."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

from evaluation.expanded.run import sha,write
from evaluation.multimodel.run import run

FROZEN_SUMMARY='53cc0947a9b135e76e43e463bf35300fe3b8d6efc3a6011fab5a3e26dc7dde56'
ORIGINAL_EVALUATOR='6cee0601afccf102f591cae66d1535d22f5fd17b'
TASK_IDS=('replay-cell-700','workflow-cell')
BREADTH_TASK_IDS=('cell-450','restitution-550','slab-dt10','organ-150','replay-cell-700','workflow-cell')

def select_original_tasks(tasks,coverage='smoke'):
    ids=TASK_IDS if coverage=='smoke' else BREADTH_TASK_IDS if coverage=='breadth' else None
    if ids is None:raise ValueError('Unknown original coverage')
    result=[]
    for tid in ids:
        found=[t for t in tasks if t['id']==tid]
        if len(found)!=1:raise ValueError('Missing or duplicate original task: '+tid)
        result.append(found[0])
    return result

FROZEN_FILES=(
    'evaluation/expanded/verify.py','evaluation/expanded/catalog.py','evaluation/expanded/design.py',
    'evaluation/ca09/benchmark.py','evaluation/ca09/oracle.py','evaluation/ca09/artifacts.py',
    'evaluation/ca09/suite.py','evaluation/ca09/access.py','evaluation/ca09/linux_access.py',
    'evaluation/ca06/host_acceptance.py','evaluation/studies/protocol.py',
    'evaluation/studies/verify.py','evaluation/visuals/prepare.py',
)


def original_tasks(raw,coverage='smoke'):
    if hashlib.sha256(raw).hexdigest()!=FROZEN_SUMMARY:raise ValueError('Exact immutable CA-16 primary summary required')
    summary=json.loads(raw);cases=summary['cases'];protocol=summary['protocol']
    if len(cases)!=108 or protocol['evaluator_commit']!=ORIGINAL_EVALUATOR:raise ValueError('Original baseline identity mismatch')
    if {arm:sum(c['passed'] for c in cases if c['arm']==arm) for arm in ('autocarp','native')}!={'autocarp':36,'native':17}:raise ValueError('Original baseline outcomes changed')
    return summary,select_original_tasks(protocol['tasks'],coverage)


def frozen_grader_files(source):
    hashes={}
    for rel in FROZEN_FILES:
        original=subprocess.check_output(['git','show',ORIGINAL_EVALUATOR+':'+rel],cwd=source)
        digest=hashlib.sha256(original).hexdigest()
        if sha(Path(source)/rel)!=digest:raise ValueError('Original grader/public-preparation dependency changed: '+rel)
        hashes[rel]=digest
    return hashes


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('root','spec','source-summary','core-gate'):p.add_argument('--'+name,required=True)
    p.add_argument('--coverage',choices=('smoke','breadth'),default='smoke');p.add_argument('--delivery-gate')
    args=p.parse_args();source=Path(__file__).resolve().parents[2];root=Path(args.root).resolve();root.mkdir(parents=True,exist_ok=False)
    phase='preflight';model=None
    def status(state='running',**kw):write(root/'status.json',{'state':state,'phase':phase,'model':model,'dataset':'original-ca16',**kw})
    status()
    try:
        summary,tasks=original_tasks(Path(args.source_summary).read_bytes(),args.coverage);grader_hashes=frozen_grader_files(source)
        if subprocess.check_output(['git','status','--porcelain'],cwd=source,text=True).strip():raise ValueError('Clean committed evaluator required')
        private=json.loads(Path(args.spec).read_text());profiles=private['model_profiles'];candidate=private['variants']['revised_plugin']
        if len(profiles)!=2 or {m['key'] for m in profiles}!={'ergo','gemma31b'}:raise ValueError('Both development models required')
        gate=json.loads(Path(args.core_gate).read_text())
        if gate.get('passed') is not True or gate.get('candidate_commit')!=candidate['source_commit'] or gate.get('wheel_sha256')!=sha(candidate['wheel']):raise ValueError('Real product gate must bind the exact installed candidate')
        if args.coverage=='breadth':
            if not args.delivery_gate:raise ValueError('Broader diagnostic requires a real original replay/report delivery gate')
            delivery=json.loads(Path(args.delivery_gate).read_text())
            if delivery.get('passed') is not True or delivery.get('candidate_commit')!=candidate['source_commit'] or delivery.get('wheel_sha256')!=sha(candidate['wheel']):raise ValueError('Original replay/report delivery gate must bind the candidate')
        planned=len(tasks)*len(profiles)
        plan={'scope':'Known original-task development, not a fresh native comparison or generalization claim',
              'dataset':'original-ca16','frozen_primary_summary_sha256':FROZEN_SUMMARY,'historical_baseline':{'autocarp':{'passed':36,'total':54},'native':{'passed':17,'total':54},'model':'Pi + Ergo','scores_unchanged':True},
              'original_evaluator_commit':ORIGINAL_EVALUATOR,'frozen_grader_files':grader_hashes,
              'coverage':args.coverage,'user_requested_broader_diagnostic':args.coverage=='breadth','tasks':[t['id'] for t in tasks],'task_descriptor_sha256':{t['id']:hashlib.sha256(json.dumps(t,sort_keys=True,allow_nan=False).encode()).hexdigest() for t in tasks},
              'prompt_sha256':{t['id']:hashlib.sha256(t['prompt'].encode()).hexdigest() for t in tasks},
              'task_budgets_s':{t['id']:t['seconds'] for t in tasks},'models':[m['key'] for m in profiles],
              'planned_attempts':planned,'trials':1,'arms':['revised_plugin'],'max_tools':120,'repeated_calls_without_progress_limit':8,
              'selection':('Fixed first declared original variant per family:cell,restitution,tissue,organ,analysis/replay,workflow;chosen before new outcomes. User explicitly requested broader diagnostics despite prior failed four-case gate.' if args.coverage=='breadth' else 'Fixed replay-cell-700 regression and workflow-cell report task before running any new outcomes. Original workflows were a documented weakness; this pair is not representative multiscale coverage.'),
              'candidate_commit':candidate['source_commit'],'core_wheel_sha256':sha(candidate['wheel']),
              'evaluator_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip(),
              'manual_case_assistance':False,'automatic_case_retries':False,'automatic_expansion':False,
              'original_contract':'Exact original answer.json/figure.png/figure.csv requests and response schemas; no CA-18 completion contract injected.',
              'costs':'All attempts, failures, token/cache coverage, tools and elapsed time; monetary/GPU cost unknown.',
              'limits':['Separate from harder CA-18 development. Do not pool these outcomes or substitute old2.1x for a new measured effect.','Single known-task trial per model; historical Ergo baseline cannot establish a Gemma gain.','Original grader discovery limitations stay frozen and documented separately.','Current Pi/model API/hosting versions are recorded; prospective arm-matched evaluation is required before a new efficacy claim.']}
        write(root/'plan.json',plan)
        env=os.environ|private['common']['mcp_server']['env'];env['PATH']=str(Path(candidate['command']).parent)+':'+':'.join(private['common']['host_bin_dirs'])+':'+env.get('PATH','/usr/bin:/bin')
        env.update(PYTHONPATH=str(source/'src'),AUTOCARP_INTEGRATION='1',AUTOCARP_MCP_INTEGRATION='1',AUTOCARP_MCP_COMMAND=candidate['command']+' -m autocarp.mcp_server',AUTOCARP_MCP_CWD=str(source),AUTOCARP_CLI_CWD=str(source),AUTOCARP_CA05_EVIDENCE_DIR=str(root/'integration-evidence'))
        with (root/'required-tests.log').open('wb') as log:result=subprocess.run([candidate['command'],'-m','unittest','discover','-s','tests','-v'],cwd=source,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=600)
        if result.returncode:raise RuntimeError('Required regression suite failed before agents')
        records=[]
        for profile in profiles:
            model=profile['key'];phase='original-development-attempts';status(completed=len(records),planned=planned)
            spec=json.loads(json.dumps(private['common']));spec.update(source_commit=candidate['source_commit'],wheel=candidate['wheel'],skill_source=candidate['skill_source']);spec['mcp_server']['command']=candidate['command'];spec['pi']['models']=profile['config'];spec['model_selection']=profile['selection']
            cohort=run(root/model,{'revised_plugin':spec},tasks,FROZEN_SUMMARY,arms=('revised_plugin',),availability_budget_s=60,task_protocol='ca16',progress=lambda m,c,n,t,a:status(completed=len(records)+c,planned=planned,task=t,arm=a))
            for c in cohort['cases']:records.append({k:c[k] for k in ('task_id','passed','failure_class','checks','duration_s','tool_calls','usage','usage_coverage','execution_integrity','plugin_adoption')}|{'model':model,'case_path':model+'/'+c['case_path']})
            write(root/'development-results.json',{'complete':len(records)==planned,'gate_passed':len(records)==planned and all(c['passed'] and c['execution_integrity']['cleanup_passed'] for c in records),'records':records,'comparative_efficacy_claim':False,'dataset':'original-ca16'})
        phase='complete';status('complete_awaiting_review',completed=planned,planned=planned,gate_passed=all(c['passed'] for c in records),automatic_expansion=False)
    except Exception as error:
        status('infrastructure_blocked',error=type(error).__name__+': '+str(error)[:600],partial_attempts_preserved=True);raise


if __name__=='__main__':main()
