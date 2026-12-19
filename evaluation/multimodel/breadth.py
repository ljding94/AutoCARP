"""One predeclared family pair at a time after the matching candidate passes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

from evaluation.expanded.run import write,sha
from evaluation.multimodel.campaign import FROZEN_CA18
from evaluation.multimodel.development import TASK_IDS
from evaluation.multimodel.run import run

FAMILIES={'restitution':'restitution-575','tissue':'slab-dx450','organ':'organ-175','report':'workflow-cell'}


def predecessor_tasks(family):
    names=list(FAMILIES);index=names.index(family)
    return tuple(TASK_IDS) if index==0 else (FAMILIES[names[index-1]],)


def require_predecessor(results,plan,candidate,family):
    expected={(model,task) for model in ('ergo','gemma31b') for task in predecessor_tasks(family)}
    records=results.get('records',[])
    required={'completion_contract','resolved_parameters','reported_measurements','independent_raw_science','plot_clock_and_values','project_isolation_selftest','agent_finished','no_live_case_processes','valid_timing','inputs_unchanged'}
    if plan.get('candidate_commit')!=candidate:raise ValueError('Predecessor must use the same immutable product candidate')
    if results.get('complete') is not True or results.get('gate_passed') is not True:raise ValueError('Predecessor gate has not passed; do not expand')
    if len(records)!=len(expected) or {(c['model'],c['task_id']) for c in records}!=expected:raise ValueError('Predecessor is not the complete predeclared model/task gate')
    if any(c.get('passed') is not True or c.get('helper_call_observed') is not True or not required<=set(c.get('checks',{})) or not all(v is True for v in c['checks'].values()) for c in records):raise ValueError('Predecessor lacks scientific/adoption/integrity acceptance')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('root','spec','source-summary','core-gate','predecessor'):p.add_argument('--'+name,required=True)
    p.add_argument('--family',choices=tuple(FAMILIES),required=True);a=p.parse_args()
    source=Path(__file__).resolve().parents[2];root=Path(a.root).resolve();root.mkdir(parents=True,exist_ok=False)
    model=None;phase='preflight'
    def status(state='running',**kw):write(root/'status.json',{'state':state,'phase':phase,'model':model,'family':a.family,**kw})
    status()
    try:
        private=json.loads(Path(a.spec).read_text());v=private['variants']['revised_plugin'];prev=Path(a.predecessor)
        require_predecessor(json.loads((prev/'development-results.json').read_text()),json.loads((prev/'plan.json').read_text()),v['source_commit'],a.family)
        raw=Path(a.source_summary).read_bytes();digest=hashlib.sha256(raw).hexdigest();frozen=json.loads(raw)
        if digest!=FROZEN_CA18:raise ValueError('Exact frozen CA-18 source required')
        matches=[t for t in frozen['protocol']['tasks'] if t['id']==FAMILIES[a.family]]
        if len(matches)!=1:raise ValueError('Missing or duplicate predeclared breadth task')
        for rel in ('evaluation/reliability/verify.py','evaluation/reliability/registry.py','evaluation/reliability/contract.py'):
            expected=[h for path,h in frozen['protocol']['evaluator_source_sha256'].items() if path.endswith('/'+rel)]
            if len(expected)!=1 or sha(source/rel)!=expected[0]:raise ValueError('Frozen primary scientific/contract checks changed')
        if subprocess.check_output(['git','status','--porcelain'],cwd=source,text=True).strip():raise ValueError('Use a clean committed evaluator')
        profiles=private['model_profiles']
        if len(profiles)!=2 or {x['key'] for x in profiles}!={'ergo','gemma31b'}:raise ValueError('Both development models are required')
        gate=json.loads(Path(a.core_gate).read_text())
        if gate.get('passed') is not True or gate.get('candidate_commit')!=v['source_commit'] or gate.get('wheel_sha256')!=sha(v['wheel']):raise ValueError('Real core gate must bind the candidate')
        write(root/'plan.json',{'scope':'Known-task development breadth pair; not comparative efficacy/generalization','family':a.family,'tasks':[FAMILIES[a.family]],'models':[x['key'] for x in profiles],'planned_attempts':2,'candidate_commit':v['source_commit'],'evaluator_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip(),'source_ca18_summary_sha256':digest,'predecessor_results_sha256':sha(prev/'development-results.json'),'predecessor_plan_sha256':sha(prev/'plan.json'),'task_budget_s':matches[0]['seconds'],'max_tools':120,'manual_help':False,'automatic_case_retries':False,'automatic_expansion':False,'selection':'First declared variant of each required family, in fixed restitution/tissue/organ/report order. No outcome-based selection.','monetary_cost':'Unknown without sourced prices.'})
        env=os.environ|private['common']['mcp_server']['env'];env['PATH']=str(Path(v['command']).parent)+':'+':'.join(private['common']['host_bin_dirs'])+':'+env.get('PATH','/usr/bin:/bin')
        env.update(PYTHONPATH=str(source/'src'),AUTOCARP_INTEGRATION='1',AUTOCARP_MCP_INTEGRATION='1',AUTOCARP_MCP_COMMAND=v['command']+' -m autocarp.mcp_server',AUTOCARP_MCP_CWD=str(source),AUTOCARP_CLI_CWD=str(source),AUTOCARP_CA05_EVIDENCE_DIR=str(root/'integration-evidence'))
        with (root/'required-tests.log').open('wb') as log:check=subprocess.run([v['command'],'-m','unittest','discover','-s','tests','-v'],cwd=source,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=600)
        if check.returncode:raise RuntimeError('Required regression suite failed before agents')
        records=[]
        for profile in profiles:
            model=profile['key'];phase='breadth-attempts';status(completed=len(records),planned=2)
            spec=json.loads(json.dumps(private['common']));spec.update(source_commit=v['source_commit'],wheel=v['wheel'],skill_source=v['skill_source']);spec['mcp_server']['command']=v['command'];spec['pi']['models']=profile['config'];spec['model_selection']=profile['selection']
            summary=run(root/model,{'revised_plugin':spec},matches,digest,arms=('revised_plugin',),availability_budget_s=60,progress=lambda m,c,n,t,arm:status(completed=len(records)+c,planned=2,task=t))
            for case in summary['cases']:records.append({k:case[k] for k in ('task_id','passed','checks','failure_class','duration_s','tool_calls','usage','usage_coverage')}|{'model':model,'helper_call_observed':case['plugin_adoption'],'case_path':model+'/'+case['case_path']})
            write(root/'development-results.json',{'complete':len(records)==2,'gate_passed':len(records)==2 and all(c['passed'] and c['helper_call_observed'] for c in records),'records':records,'comparative_efficacy_claim':False})
        phase='complete';status('complete_awaiting_review',completed=2,planned=2,gate_passed=all(c['passed'] and c['helper_call_observed'] for c in records),automatic_expansion=False)
    except Exception as error:
        status('blocked',error=type(error).__name__+': '+str(error)[:600],partial_attempts_preserved=True);raise


if __name__=='__main__':main()
