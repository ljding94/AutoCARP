"""Matched native/old/revised development runs on the unchanged CA-18 tasks."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import time

from evaluation.ca09.access import uses_plugin
from evaluation.ca09.benchmark import events
from evaluation.ca09.bounded import run as bounded_run,Limits,artifact_version
from evaluation.expanded.run import input_hashes,sha,write
from evaluation.multimodel.models import selection,check_model,ModelUnavailable,host_command
from evaluation.reliability.cleanup import cleanup
from evaluation.reliability.contract import write_contract
from evaluation.reliability.metrics import event_usage,compare
from evaluation.reliability.run import completion_prompt
from evaluation.remote.campaign import runtime_identity

ARMS=('native','old_plugin','revised_plugin')


def schedule(tasks,trials=1,arms=ARMS):
    if not arms or len(set(arms))!=len(arms) or not set(arms)<=set(ARMS):raise ValueError('Use distinct known arms')
    for trial in range(1,trials+1):
        for i,task in enumerate(tasks):
            offset=(i+trial-1)%len(arms);order=arms[offset:]+arms[:offset]
            for arm in order:yield task,trial,arm


class Availability:
    def __init__(self,chosen,path,budget=21600):self.chosen=chosen;self.path=Path(path);self.budget=budget;self.spent=0
    def wait(self):
        start=time.monotonic()
        while True:
            try:
                check_model(self.chosen['endpoint'],self.chosen['id'])
                self.spent+=time.monotonic()-start;write(self.path,{'paused':False,'spent_s':self.spent,'model':self.chosen['id']});return
            except ModelUnavailable:
                elapsed=time.monotonic()-start
                write(self.path,{'paused':True,'spent_s':self.spent+elapsed,'model':self.chosen['id'],'between_attempts_only':True})
                if self.spent+elapsed>=self.budget:raise RuntimeError('Selected local model outage budget exhausted; no cloud fallback or case retries')
                time.sleep(min(30,self.budget-self.spent-elapsed))


def variant_identities(variants,source=None):
    return {arm:runtime_identity(spec,source) for arm,spec in variants.items() if arm!='native'}


def prepare_attempt(spec,case,task,arm,task_protocol):
    """Preserve the original answer.json request; apply newer contracts only to CA-18."""
    if task_protocol not in ('ca16','ca18'):raise ValueError('Unknown frozen task protocol')
    ws,command,env=host_command(spec,case,task,arm)
    if task_protocol=='ca18':
        command=completion_prompt(command);write_contract(ws,task)
        with (ws/'reference.md').open('a') as f:f.write('\nFor calibration use the pinned tutorial run.py; it explicitly passes --tol 0.0001 to tuneCV. Bare tuneCV defaults are not the requested protocol.\n')
    return ws,command,env


def run(root,variants,tasks,source_summary_sha256,trials=1,progress=None,arms=ARMS,availability_budget_s=21600,task_protocol='ca18'):
    """Use the declared frozen task protocol, never translate between deliverable contracts."""
    if task_protocol=='ca18':
        from evaluation.reliability.verify import grade
    elif task_protocol=='ca16':
        from evaluation.expanded.verify import grade
    else:raise ValueError('Unknown frozen task protocol')
    root=Path(root).resolve();root.mkdir(parents=True,exist_ok=False)
    source=Path(__file__).resolve().parents[2]
    if platform.system()!='Linux' or not arms or not set(arms)<=set(ARMS) or len(set(arms))!=len(arms) or set(variants)!=set(arms):raise ValueError('Explicit known arms and Linux isolation are required')
    selected={arm:selection(s) for arm,s in variants.items()}
    if len({json.dumps(v,sort_keys=True) for v in selected.values()})!=1:raise ValueError('Every arm must use the identical model selection')
    first=arms[0];model=selected[first];config_hashes={sha(s['pi']['models']) for s in variants.values()}
    model_config=json.loads(Path(variants[first]['pi']['models']).read_text());provider_config=model_config['providers'][model['provider']];model_record=next(m for m in provider_config['models'] if m['id']==model['id'])
    public_model_config={k:model_record.get(k) for k in ('id','reasoning','contextWindow','maxTokens','input')}
    public_model_config['api']=model_record.get('api',provider_config.get('api'));public_model_config['client_thinking_mode']='off'
    if len(config_hashes)!=1:raise ValueError('Every arm must use identical model configuration bytes')
    simulation_keys=('AUTOCARP_OPENCARP_ROOT','AUTOCARP_CARPUTILS_PYTHON','AUTOCARP_CARPUTILS_SETTINGS','OPENCARP_PARAM_COMPARE','OMP_NUM_THREADS','OPENBLAS_NUM_THREADS')
    if len({json.dumps({k:s['mcp_server']['env'].get(k) for k in simulation_keys},sort_keys=True) for s in variants.values()})!=1:raise ValueError('Scientific environment differs across arms')
    variants=json.loads(json.dumps(variants));config=root/'config';config.mkdir()
    shutil.copyfile(variants[first]['pi']['models'],config/'models.json')
    for arm,s in variants.items():
        s['pi']['models']=str(config/'models.json')
        if arm!='native':
            dest=config/arm/'skills';shutil.copytree(Path(s['skill_source'])/'skills',dest);s['skill_source']=str(dest.parent)
    identities=variant_identities(variants,source);inputs=input_hashes(tasks)
    references={str(Path(t['references_root'])/name):sha(Path(t['references_root'])/name) for t in tasks for name in ('expected.json','provenance.json')}
    frozen={str(p):sha(p) for folder in ('src','evaluation') for p in (source/folder).rglob('*.py')}
    skills={str(p.relative_to(config)):sha(p) for p in config.rglob('*') if p.is_file()}
    plan=list(schedule(tasks,trials,arms));availability=Availability(model,root/'availability.json',budget=availability_budget_s)
    protocol={'protocol_version':1,'scope':'CA-19 matched development on fixed known '+task_protocol.upper()+' tasks','task_protocol':task_protocol,
        'evaluator_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip(),
        'source_'+task_protocol+'_summary_sha256':source_summary_sha256,'tasks':tasks,'arms':list(arms),'trials':trials,'planned_attempts':len(plan),
        'model':model['qualified_id'],'model_label':model.get('label',model['id']),'weights_attested':False,'model_configuration_sha256':next(iter(config_hashes)),'public_model_configuration':public_model_config,
        'pi_version':subprocess.check_output([variants[first]['pi']['binary'],'--version'],text=True,env={**os.environ,'PATH':os.pathsep.join(variants[first]['host_bin_dirs'])+':'+os.environ.get('PATH','/usr/bin:/bin')}).strip(),
        'variant_commits':{arm:s['source_commit'] for arm,s in variants.items() if arm!='native'},'runtime_identities':identities,
        'input_hashes':inputs,'reference_hashes':references,'evaluator_source_sha256':frozen,'config_skill_hashes':skills,
        'primary_grader':('Unchanged evaluation.reliability.verify + registry.' if task_protocol=='ca18' else 'Unchanged original evaluation.expanded.verify and its scientific dependencies.')+' Exact frozen task descriptors/prompts and scientific thresholds.',
        'primary_outcome':'Complete scientific/deliverable acceptance plus the same recorded execution/integrity gates.',
        'secondary_outcome':('Separately labeled metadata-tolerant source/science audit after all primary records. Ignores extra object keys only; never replaces primary scores.' if task_protocol=='ca18' else 'No replacement regrading. Known original artifact-discovery limitations remain documented separately.'),
        'target_revised_fraction':.8,'per_task_seconds':{t['id']:t['seconds'] for t in tasks},'max_tools_per_attempt':120,'identical_calls_without_progress_limit':8,
        'order':'Declared-arm rotation across tasks/trials; attempts and model cohorts sequential. Full comparison defaults to all three arms.',
        'availability_budget_s':availability_budget_s,
        'automatic_retries':False,'manual_help':False,'pricing':None,'monetary_cost':'Unknown; zero-valued client prices are not real compute cost.',
        'limitations':['These '+task_protocol.upper()+' tasks were seen during development. This is not a held-out generalization test.',
            'Report model cohorts separately. Provider API/context limits and hardware differ across models; within-model arm settings are identical.',
            'Parameter variants/repeats are correlated. Paired contrasts are descriptive, not 108 independent scientific problems.',
            ('Strict extra-metadata rejection is a known public-contract ambiguity. Primary verdicts preserved; secondary audit distinguishes this effect.' if task_protocol=='ca18' else 'Original graders have documented artifact-discovery limitations; unchanged primary scores and separate audits must not be conflated.'),
            'Prepared simulator/anatomy only; physiological validation and fresh-install success remain separate.',
            'Model requests, full/cohort and success-only time/tools/tokens, cache counters and usage coverage are retained. Dollar/GPU compute costs are not inferred.']}
    write(root/'protocol.json',protocol);results=[]
    def status(state='running',**extras):write(root/'run-status.json',{'state':state,'completed':len(results),'planned':len(plan),'model':model['id'],**extras})
    status()
    try:
        for task,trial,arm in plan:
            availability.wait()
            if any(sha(p)!=h for p,h in frozen.items()) or any(sha(p)!=h for p,h in references.items()):raise RuntimeError('Frozen evaluator/reference manifest changed')
            if {str(p.relative_to(config)):sha(p) for p in config.rglob('*') if p.is_file()}!=skills:raise RuntimeError('Model/skill configuration changed')
            if variant_identities(variants)!=identities:raise RuntimeError('Candidate runtime changed')
            case=root/'pi'/task['id']/f'trial-{trial}'/arm;case.mkdir(parents=True,exist_ok=False)
            status(task=task['id'],arm=arm,trial=trial)
            if progress:progress(model['id'],len(results),len(plan),task['id'],arm)
            ws,command,env=prepare_attempt(variants[arm],case,task,arm,task_protocol)
            plugin=next(Path(variants[arm]['mcp_server']['command']).parent.parent.glob('lib/python*/site-packages/autocarp/mcp_server.py'))
            probes=[]
            grader_path=Path(__file__).parents[1]/('reliability/verify.py' if task_protocol=='ca18' else 'expanded/verify.py')
            for label,target,allowed in (('arm_plugin',plugin,arm!='native'),('hidden_reference',Path(task['references_root'])/'expected.json',False),('grader',grader_path,False)):
                code=subprocess.run([*command[:3],'/bin/cat',str(target)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode
                probes.append({'target':label,'expected_readable':allowed,'passed':(code==0)==allowed})
            write(case/'isolation-probes.json',probes)
            if not all(p['passed'] for p in probes):raise RuntimeError('Arm/reference/grader isolation probe failed')
            wall=time.time();mono=time.monotonic()
            term=bounded_run(command,ws,env,case/'events.jsonl',case/'stderr.log',Limits(seconds=task['seconds'],tools=120,repeated_calls=8),ready=lambda:False,progress=lambda:artifact_version(ws))
            elapsed=time.time()-wall;awake=time.monotonic()-mono;code=124 if term['stop_reason']=='time_limit' else term['exit_code']
            timing={'exit_code':code,'actual_process_exit_code':term['exit_code'],'duration_wall_s':elapsed,'duration_monotonic_s':awake,'clock_gap_s':elapsed-awake,'suspension_or_clock_jump':term['stop_reason']=='clock_gap' or abs(elapsed-awake)>5}
            write(case/'timing.json',timing);clean=cleanup(ws);write(case/'cleanup.json',clean)
            calls,_,parsed=events('pi',case/'events.jsonl');usage=event_usage(case/'events.jsonl');result=grade(task,ws)
            result=json.loads(json.dumps(result,default=lambda x:x.item(),allow_nan=False))
            result['checks'].update(project_isolation_selftest=True,agent_finished=code==0 and parsed['completed'],valid_timing=not timing['suspension_or_clock_jump'])
            cleanup_passed=clean['passed'] and not clean['case_processes_alive_at_agent_exit']
            if task_protocol=='ca18':result['checks']['no_live_case_processes']=cleanup_passed
            else:result['execution_integrity']={'cleanup_passed':cleanup_passed,'scope':'Additional safety observation; not retroactively added to original primary checks.'}
            passed=all(result['checks'].values());failure='accepted' if passed else 'timed_out' if code==124 else 'agent_incomplete' if not result['checks']['agent_finished'] else 'scientific_or_deliverable_mismatch'
            if term['stop_reason'] in ('tool_limit','repeated_call_without_artifact_progress'):failure=term['stop_reason']
            result.update(passed=passed,host='pi',arm=arm,trial=trial,model=model['qualified_id'],task_id=task['id'],family=task['family'],scale=task['scale'],title=task['title'],
                duration_s=elapsed,tool_calls=len(calls),usage={**usage['tokens'],'reasoning':usage['reasoning_tokens']},usage_coverage=usage['coverage'],model_calls=usage['coverage']['started_model_messages'],events_sha256=usage['events_sha256'],
                timing=timing,termination=term,exit_code=code,failure_class=failure,plugin_adoption=uses_plugin(calls),interventions=0,case_path=str(case.relative_to(root)))
            write(case/'verification.json',result);write(case/'tool-calls.json',calls);write(case/'answer-and-trace.json',{'final_message':parsed['final_message'],'completed':parsed['completed']})
            results.append(result);write(root/'summary.json',{'protocol':protocol,'cases':results});status()
            print(json.dumps({k:result[k] for k in ('model','task_id','arm','trial','passed','duration_s','tool_calls')}),flush=True)
            if task_protocol=='ca16' and not cleanup_passed:raise RuntimeError('Case cleanup failed; preserve the verdict and stop before another attempt')
            if not result['checks']['valid_timing']:raise RuntimeError('Case timing invalid')
        if input_hashes(tasks)!=inputs or variant_identities(variants)!=identities or any(sha(p)!=h for p,h in references.items()):raise RuntimeError('Final input/runtime/reference integrity failed')
        write(root/'input-integrity.json',{'passed':True,'sources':inputs,'reference_hashes':references,'runtime_unchanged':True})
        for result in results:
            result['checks']['inputs_unchanged']=True;result['passed']=all(result['checks'].values());write(root/result['case_path']/'verification.json',result)
        summary={'protocol':protocol,'cases':results};write(root/'summary.json',summary);write(root/'resources.json',compare(summary))
        status('complete_awaiting_review')
        return summary
    except Exception as error:
        write(root/'summary.json',{'protocol':protocol,'cases':results});status('infrastructure_blocked',error=type(error).__name__+': '+str(error)[:700]);raise
