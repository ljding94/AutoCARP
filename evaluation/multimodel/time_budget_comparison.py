"""Separate CA-19 actor-wall-time sensitivity condition: fresh all24 attempts.
Only task seconds are multiplied1.5 for BOTH arms; baseline verdicts stay intact.
Known post-selection tasks, preconfigured host, descriptive stochastic tradeoff.
"""
import argparse, hashlib, json, os
from pathlib import Path
import subprocess, sys, time, secrets

EVALUATOR = Path('/home/ldq/Work/AutoCARP/campaigns/ca19-swarm-evaluator1')
EVALUATOR_COMMIT = '51bc6b050d473a1d9a78fe4aa55443f4360f8a37'
CANDIDATE_COMMIT = '45d6cdf9928664b4da7f63a12a9ce4c730b68af4'
WHEEL_SHA256 = '9818782ffaff6799f4e276c255756bdc04ab976e32eb1a999fda50a5cf08ab05'
PARENT_OUTCOMES_SHA256 = '723cdb663b21e362e2d9370634a3c838193674573ae7152a9ca84662cd0b8273'
MAX_WALL_S = 28800
TIME_FACTOR = 1.5
BASELINE_WRAPPER_SHA256 = '0963df52c5d079ebc8c7231e6b22235cec53553dac0880379dd5db8280786ba0'
SPEC_SHA256 = '55a1709cb39f30d5d3fc0acbde2128489e09706a5180beb3ec6e794ba4511553'

def total(value,decimals=False):
    return 'unknown' if value is None else str(round(value,2) if decimals else value)

def render_pdf(root,manifest,result):
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle
    styles=getSampleStyleSheet();story=[Paragraph('CA-19 paired known-variant comparison',styles['Title']),Paragraph(manifest['scope'],styles['BodyText']),Paragraph('Observed %s / planned 24 attempts; complete=%s; %s unattempted slots (not zero-cost failures).'%(result['recorded_attempts'],result['complete'],result['unattempted_slots']),styles['BodyText']),Spacer(1,12)]
    for model,report in result['per_model'].items():
        table=[['Model / arm','Primary accepted','Primary recorded','All attempts','All tools','All seconds','Complete usage']]
        costs=report.get('orchestration',report)['groups']
        for arm in sorted(set(report['groups'])|set(costs)):
            g=report['groups'].get(arm,{'passed':0,'attempts':0});all_attempts=costs.get(arm,report['groups'].get(arm))
            tools=all_attempts['resources']['tool_calls'];seconds=all_attempts['resources']['duration_s']
            table.append([model+' / '+arm,g['passed'],g['attempts'],all_attempts['attempts'],total(None if tools['missing'] else tools['sum']),total(None if seconds['missing'] else seconds['sum'],True),all_attempts['token_usage_coverage']['complete_attempts']])
        view=Table(table,hAlign='LEFT');view.setStyle(TableStyle([('GRID',(0,0),(-1,-1),.3,colors.grey),('BACKGROUND',(0,0),(-1,0),colors.whitesmoke)]));story.extend([view,Spacer(1,16)])
    story.append(Paragraph('Primary verdicts are unchanged. All attempts, partial usage and separately labeled orchestration groups are retained in aggregate.json. Paired outcomes are descriptive. Monetary/GPU cost is unknown; original historical scores remain unchanged.',styles['BodyText']))
    SimpleDocTemplate(str(root/'report.pdf'),pagesize=(842,595)).build(story)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--baseline');p.add_argument('--root',required=True);p.add_argument('--loop');p.add_argument('--candidate',default='03');p.add_argument('--release');p.add_argument('--release-sha256');p.add_argument('--worker-token')
    action=p.add_mutually_exclusive_group(required=True);action.add_argument('--freeze',action='store_true');action.add_argument('--run',action='store_true');action.add_argument('--worker',type=int)
    a=p.parse_args();sys.path.insert(0,str(EVALUATOR))
    from evaluation.multimodel.iteration import (checked_plan,checked_candidate,diagnostic_gate,outcomes,locked,load,sha,save_new,
        select_tasks,CONFIRMATION,DIAGNOSTIC,remaining,run_process,emergency_cleanup,digest)
    from evaluation.multimodel.original import FROZEN_SUMMARY
    from evaluation.multimodel.run import run
    from evaluation.reliability.metrics import compare,event_usage
    from evaluation.ca09.benchmark import events as parse_events
    from evaluation.ca09.process import processes
    if any(not Path(sys.modules[name].__file__).resolve().is_relative_to(EVALUATOR.resolve()) for name in ('evaluation.multimodel.iteration','evaluation.multimodel.run')):
        raise ValueError('Invoke absolute standalone script with immutable E imports; local evaluation package already loaded')
    root=Path(a.root).resolve();script=Path(__file__).resolve();os.umask(0o077)
    def write(path,value):
        tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,indent=2,allow_nan=False)+'\n');tmp.replace(path)
    def parent_identity(loop,candidate):
        plan,tasks=checked_plan(loop);record,spec=checked_candidate(loop,candidate,plan);rows=outcomes(loop,candidate,'diagnostic')
        expected={(m,t) for m,ids in DIAGNOSTIC.items() for t in ids}
        if (candidate!='03' or record['seal']['candidate_commit']!=CANDIDATE_COMMIT or record['seal']['wheel_sha256']!=WHEEL_SHA256
            or record['spec_sha256']!=SPEC_SHA256 or len(rows)!=8 or {(r['model'],r['task_id']) for r in rows}!=expected or sum(r.get('passed') is True for r in rows)!=6
            or digest(rows)!=PARENT_OUTCOMES_SHA256 or diagnostic_gate(rows)
            or not all(r.get('cleanup_passed') is True and r.get('inputs_unchanged') is True and not r.get('interrupted') for r in rows)):
            raise ValueError('Exact frozen six-of-eight candidate03 parent with failed strict gate and intact inputs/cleanup required')
        suite=loop/'candidates'/candidate/'required-suite.json';receipt=load(suite)
        if receipt.get('passed') is not True or sha(suite.with_name('required-suite.log'))!=receipt.get('log_sha256'):raise ValueError('Parent required regression receipt/log mismatch')
        return plan,record,spec,rows,tasks
    def extended(tasks):
        copies=json.loads(json.dumps(tasks))
        for original,clone in zip(tasks,copies):
            clone['seconds']=original['seconds']*TIME_FACTOR
            if digest({k:v for k,v in clone.items() if k!='seconds'})!=digest({k:v for k,v in original.items() if k!='seconds'}):raise ValueError('Non-time descriptor changed')
        return copies
    def baseline_identity(base,release,plan,tasks):
        bp=load(base/'plan.json');aggregate=load(base/'aggregate.json');status=load(base/'status.json')
        if (sha(base/'plan.json')!=load(base/'plan-seal.json')['sha256'] or sha(base/'plan.json')!=release['baseline_plan_sha256']
            or sha(base/'aggregate.json')!=release['baseline_aggregate_sha256'] or bp['wrapper_sha256']!=BASELINE_WRAPPER_SHA256
            or not aggregate.get('complete') or aggregate.get('recorded_attempts')!=24 or status.get('state')!='complete_awaiting_review' or status.get('complete') is not True):raise ValueError('Baseline24 must finish completely before new condition')
        selected=select_tasks(tasks,CONFIRMATION)
        expected={'task_sha256':{t['id']:digest(t) for t in selected},'task_seconds':{t['id']:t['seconds'] for t in selected},'prompt_sha256':{t['id']:plan['prompt_sha256'][t['id']] for t in selected},'model_seal':plan['models'],'input_reference_seal':plan['data'],'grader_seal':plan['graders'],'spec_sha256':SPEC_SHA256,'candidate_commit':CANDIDATE_COMMIT,'tools':120,'repeated_calls':8,'trials':1,'jobs':jobs_for(selected)}
        if any(bp.get(k)!=v for k,v in expected.items()):raise ValueError('Baseline task/science/model/budget identity changed')
        sealed=[];rows=[]
        for i,job in enumerate(bp['jobs']):
            folder=base/'pairs'/('%02d'%i);receipt=checked_result(folder,job)
            if receipt.get('complete') is not True or receipt.get('worker_exit_code')!=0:raise ValueError('Baseline pair integrity incomplete')
            summary=folder/'cohort/summary.json';saved=load(summary)['cases'];rows.extend((job['model'],{**c,'case_path':str(summary.parent.relative_to(base)/c['case_path']),'source_summary_sha256':sha(summary)}) for c in saved)
            sealed.append({'pair':i,'result_sha256':sha(folder/'result.json'),'summary_sha256':sha(summary)})
        if len(list((base/'pairs').glob('*/result.json')))!=12:raise ValueError('Baseline exact12 pairs required')
        actual={(m,c['task_id'],c['arm'],c['trial']):c for m,c in rows}
        reported={(c['model_key'],c['task_id'],c['arm'],c['trial']):c for c in aggregate['cases']}
        if len(actual)!=24 or len(aggregate['cases'])!=24 or set(actual)!=set(reported) or any(not reported[k].get('orchestration_complete') or not reported[k].get('primary_verdict_recorded') or any(reported[k].get(f)!=v for f,v in c.items()) for k,c in actual.items()):raise ValueError('Baseline aggregate differs from sealed source cases')
        item=release['baseline_job_status'];job=load(item['path']);command=job.get('command',[]);live=processes().get(job.get('pid'))
        if (sha(item['path'])!=item['sha256'] or job.get('state')!='succeeded' or job.get('exit_code')!=0 or job.get('stop_reason')!='process_exit' or not job.get('finished_utc')
            or type(job.get('pid')) is not int or job['pid']<=0 or not isinstance(job.get('birth'),str) or not job['birth'] or len(command)<2 or Path(command[1]).name!='accepted_comparison.py' or '--run' not in command or '--root' not in command or command[command.index('--root')+1]!=str(base) or (live and live[1]==job.get('birth'))):raise ValueError('Baseline supervisor must be terminal succeeded and root-bound')
        if sha(base/'started.json')!=load(base/'clock-seal.json')['sha256']:raise ValueError('Baseline clock seal changed')
        return {'plan_sha256':sha(base/'plan.json'),'plan_seal_sha256':sha(base/'plan-seal.json'),'started_sha256':sha(base/'started.json'),'clock_seal_sha256':sha(base/'clock-seal.json'),'aggregate_sha256':sha(base/'aggregate.json'),'status_sha256':sha(base/'status.json'),'pairs':sealed,'job_status_sha256':sha(item['path'])},aggregate
    def jobs_for(tasks):
        return [{'model':m,'task_id':t['id'],'arms':['native','revised_plugin'] if i%2==0 else ['revised_plugin','native']} for m in ('ergo','gemma31b') for i,t in enumerate(tasks)]
    def clock():
        if sha(root/'started.json')!=load(root/'clock-seal.json')['sha256']:raise ValueError('Immutable new experiment clock changed')
        start=load(root/'started.json')
        if start['deadline_unix']-start['started_unix']!=MAX_WALL_S:raise ValueError('Invalid new experiment clock')
        return remaining(root,{'max_wall_s':MAX_WALL_S})
    def complete_cases(folder,job):
        summary=folder/'cohort/summary.json';cases=load(summary).get('cases',[]) if summary.exists() else []
        expected={(job['task_id'],arm,1) for arm in job['arms']}
        return len(cases)==2 and {(c.get('task_id'),c.get('arm'),c.get('trial')) for c in cases}==expected and all(c.get('checks',{}).get('inputs_unchanged') is True and c.get('execution_integrity',{}).get('cleanup_passed') is True for c in cases)
    def checked_result(folder,job):
        receipt=load(folder/'result.json')
        if receipt['complete'] and (sha(folder/'cohort/summary.json')!=receipt.get('summary_sha256') or not complete_cases(folder,job)):raise ValueError('Completed pair summary changed')
        return receipt
    def release_claim(manifest):
        return {'experiment_root':str(root),'plan_sha256':sha(root/'plan.json'),'release_sha256':manifest['release_sha256'],'wrapper_sha256':manifest['wrapper_sha256']}
    def validate(manifest,require_claim=True):
        if sha(script)!=manifest['wrapper_sha256'] or sha(root/'plan.json')!=load(root/'plan-seal.json')['sha256']:raise ValueError('Frozen wrapper/plan changed')
        loop=Path(manifest['original_loop']);plan,record,spec,rows,tasks=parent_identity(loop,manifest['candidate_id'])
        if (plan['evaluator']['commit']!=EVALUATOR_COMMIT or sha(loop/'plan.json')!=manifest['original_plan_sha256']
            or sha(loop/'started.json')!=manifest['original_started_sha256'] or sha(loop/'candidates'/manifest['candidate_id']/'candidate.json')!=manifest['candidate_record_sha256']
            or record['spec_sha256']!=manifest['spec_sha256'] or plan['models']!=manifest['model_seal'] or plan['data']!=manifest['input_reference_seal']):raise ValueError('Original source/model/data/candidate seal changed')
        selected=extended(select_tasks(tasks,CONFIRMATION))
        frozen={'tasks':list(CONFIRMATION),'task_sha256':{t['id']:digest(t) for t in selected},'prompt_sha256':{t['id']:plan['prompt_sha256'][t['id']] for t in selected},'task_seconds':{t['id']:t['seconds'] for t in selected},'jobs':jobs_for(selected),'grader_seal':plan['graders'],'time_factor':TIME_FACTOR,'new_experiment_max_wall_s':MAX_WALL_S,'original_task_sha256':{t['id']:digest(t) for t in select_tasks(tasks,CONFIRMATION)},'non_time_task_sha256':{t['id']:digest({k:v for k,v in t.items() if k!='seconds'}) for t in selected},'tools':120,'repeated_calls':8,'trials':1,'planned_attempts':24,'required_suite_sha256':sha(loop/'candidates'/manifest['candidate_id']/'required-suite.json')}
        if any(manifest.get(k)!=v for k,v in frozen.items()):raise ValueError('Frozen tasks/prompts/graders/budgets/suite changed')
        release=load(manifest['release_path'])
        approvals=('helper_inference_finished','candidate_frozen','baseline_complete_acknowledged','both_arms_time_extension_authorized','fresh_all24_attempts_authorized','new_eight_hour_cap_authorized','known_variants_not_unseen_acknowledged','historical_baseline_not_new_control_acknowledged')
        if (sha(manifest['release_path'])!=manifest['release_sha256'] or not all(release.get(k) is True for k in approvals)
            or release.get('experiment_root')!=str(root) or release.get('parent_loop')!=str(loop) or release.get('candidate_commit')!=CANDIDATE_COMMIT
            or release.get('wheel_sha256')!=WHEEL_SHA256 or release.get('spec_sha256')!=SPEC_SHA256 or release.get('parent_outcomes_sha256')!=digest(rows)
            or release.get('code_sha256')!=sha(script) or release.get('time_factor')!=TIME_FACTOR or release.get('arms')!=['native','revised_plugin'] or release.get('max_wall_s')!=MAX_WALL_S):raise ValueError('Explicit time-budget release missing/changed')
        request=release['user_request'];authority=load(request['path'])
        required={'state':'authorized_time_budget_sensitivity','candidate_commit':CANDIDATE_COMMIT,'wheel_sha256':WHEEL_SHA256,'time_factor':TIME_FACTOR,'arms':['native','revised_plugin'],'tools':120,'repeated_calls':8,'max_wall_s':MAX_WALL_S,'original_science_and_prompts_unchanged':True,'fresh_all24_attempts':True}
        if sha(request['path'])!=request['sha256'] or any(authority.get(k)!=v for k,v in required.items()):raise ValueError('User time-budget request changed')
        base=Path(release['baseline_root']).resolve()
        if str(base)!=manifest['baseline_root']:raise ValueError('Baseline root changed')
        identity,_=baseline_identity(base,release,plan,tasks)
        if identity!=manifest['baseline_seal']:raise ValueError('Immutable completed baseline changed')
        if set(release.get('qualification_gates',{}))!={'core','original_delivery','completion','macro'}:raise ValueError('All four real qualification roles required')
        for item in release['qualification_gates'].values():
            gate=load(item['path'])
            if sha(item['path'])!=item['sha256'] or gate.get('passed') is not True or gate.get('candidate_commit')!=CANDIDATE_COMMIT or gate.get('wheel_sha256')!=WHEEL_SHA256:raise ValueError('Real candidate qualification receipt changed')
        claim=Path(manifest['release_path']+'.time-budget-claim.json')
        if require_claim and (not claim.exists() or load(claim)!=release_claim(manifest)):raise ValueError('Release already used elsewhere or missing exact comparison-root claim')
        return loop,plan,record,spec,extended(select_tasks(tasks,manifest['tasks']))
    if a.freeze:
        if not a.loop or not a.baseline or not a.release or not a.release_sha256:p.error('--freeze requires --baseline, --loop, --release and reviewed --release-sha256')
        loop=Path(a.loop).resolve();base=Path(a.baseline).resolve();release_path=Path(a.release).resolve()
        if any(root.is_relative_to(old) or old.is_relative_to(root) or release_path.is_relative_to(old) for old in (loop,base)):raise ValueError('New root/release must be separate from immutable parent')
        if sha(release_path)!=a.release_sha256:raise ValueError('Manager-reviewed release SHA mismatch')
        plan,record,spec,rows,tasks=parent_identity(loop,a.candidate)
        baseline_seal,_=baseline_identity(base,load(release_path),plan,tasks)
        tasks=extended(select_tasks(tasks,CONFIRMATION));jobs=jobs_for(tasks)
        manifest={'schema_version':1,'work_item':'CA-19','scope':'Fresh stochastic time-budget sensitivity condition on six KNOWN post-selection tasks and preconfigured host: actor wall-time seconds only1.5x for BOTH arms, scientific prompts/inputs/graders unchanged. Not counterfactual continuation, selective retries, unseen evaluation, installation/setup or final all-model evaluation. Descriptive tradeoff; no guaranteed native uplift or causal/significance claim',
            'wrapper_sha256':sha(script),'evaluator_commit':EVALUATOR_COMMIT,'original_loop':str(loop),'original_plan_sha256':sha(loop/'plan.json'),
            'original_started_sha256':sha(loop/'started.json'),'baseline_root':str(base),'baseline_seal':baseline_seal,'time_factor':TIME_FACTOR,'only_descriptor_overlay':'seconds (actor allowance), not simulator duration/timestep; inherited exact-descriptor text is qualified by this overlay','parent_outcomes_sha256':digest(rows),'old_strict_gate_passed':False,'user_accepted_parent_passes':6,'parent_total':8,'new_experiment_max_wall_s':MAX_WALL_S,'old_clock_unchanged':True,
            'candidate_id':a.candidate,'candidate_commit':record['seal']['candidate_commit'],'candidate_record_sha256':sha(loop/'candidates'/a.candidate/'candidate.json'),
            'spec_sha256':record['spec_sha256'],'model_seal':plan['models'],'input_reference_seal':plan['data'],'grader_seal':plan['graders'],
            'original_task_sha256':load(base/'plan.json')['task_sha256'],'non_time_task_sha256':{t['id']:digest({k:v for k,v in t.items() if k!='seconds'}) for t in tasks},'tasks':list(CONFIRMATION),'task_sha256':{t['id']:digest(t) for t in tasks},'prompt_sha256':{t['id']:plan['prompt_sha256'][t['id']] for t in tasks},
            'task_seconds':{t['id']:t['seconds'] for t in tasks},'tools':120,'repeated_calls':8,'trials':1,'planned_attempts':24,'jobs':jobs,
            'required_suite_sha256':sha(loop/'candidates'/a.candidate/'required-suite.json'),'release_path':str(release_path),'release_sha256':sha(release_path),
            'parent_outcome_sha256':{r['model']+'/'+r['task_id']:digest(r) for r in rows},'inherited_target_revised_fraction':'Frozen cohort metadata .8 is historical, not new eligibility or a passed gate',
            'fresh_all24_attempts':True,'time_budget_sensitivity':True,'stochastic_cache_order_limitations':'Fresh model samples, cache history and sequential condition order prevent counterfactual or causal attribution','separate_user_accepted_experiment':True,'historical_scores_unchanged':True,'automatic_retries':False,'automatic_candidate_changes':False,
            'manual_actor_help':False,'automatic_successor':False,'pricing':None,'effect_scope':'Descriptive per-model matched outcomes/costs; no promised significant edge or independent-problem significance claim'}
        root.mkdir(parents=True,exist_ok=False);save_new(root/'plan.json',manifest);save_new(root/'plan-seal.json',{'sha256':sha(root/'plan.json')})
        validate(manifest,require_claim=False);save_new(Path(str(release_path)+'.time-budget-claim.json'),release_claim(manifest))
        print(json.dumps({'state':'frozen_time_budget_condition_not_launched','planned_attempts':24,'plan_sha256':sha(root/'plan.json'),'old_strict_gate_passed':False}));return
    manifest=load(root/'plan.json');loop,plan,record,spec,tasks=validate(manifest)
    def summarize():
        records=[]
        for folder in sorted((root/'pairs').glob('*')):
            summary=folder/'cohort/summary.json'
            index=int(folder.name);job=manifest['jobs'][index];receipt=checked_result(folder,job) if (folder/'result.json').exists() else None
            saved=load(summary).get('cases',[]) if summary.exists() else [];seen={c['arm'] for c in saved}
            for c in saved:records.append({**c,'model_key':job['model'],'case_path':str(summary.parent.relative_to(root)/c['case_path']),
                'source_summary_sha256':sha(summary),'orchestration_complete':bool(receipt and receipt['complete']),'primary_verdict_recorded':True})
            for arm in job['arms']:
                case=folder/'cohort/pi'/job['task_id']/'trial-1'/arm
                if arm in seen or not case.exists():continue
                event=case/'events.jsonl';usage=event_usage(event) if event.exists() else {};timing=load(case/'timing.json') if (case/'timing.json').exists() else {}
                records.append({'model_key':job['model'],'task_id':job['task_id'],'family':next(t['family'] for t in tasks if t['id']==job['task_id']),
                    'arm':arm,'trial':1,'passed':False,'primary_verdict_recorded':False,'failure_class':'interrupted_or_infrastructure_blocked',
                    'orchestration_complete':False,'duration_s':timing.get('duration_wall_s'),'tool_calls':len(parse_events('pi',event)[0]) if event.exists() else None,
                    'usage':{**usage.get('tokens',{}),'reasoning':usage.get('reasoning_tokens')},'usage_coverage':{**usage.get('coverage',{}),'complete':False},
                    'model_calls':usage.get('coverage',{}).get('started_model_messages'),'events_sha256':usage.get('events_sha256'),'case_path':str(case.relative_to(root))})
        per_model={}
        for model in ('ergo','gemma31b'):
            rows=[r for r in records if r['model_key']==model]
            # Preserve primary verdicts in rows; exclude interrupted/incomplete pairs from derived success-only groups.
            metric_rows=[{**r,'passed':r['passed'] and r['orchestration_complete'],'failure_class':r['failure_class'] if r['orchestration_complete'] else 'incomplete_pair_orchestration'} for r in rows]
            primary=[r for r in rows if r['primary_verdict_recorded']]
            per_model[model]=compare({'protocol':{'scope':manifest['scope'],'model':model,'planned_attempts':12},'cases':primary})
            orchestration=compare({'protocol':{'scope':manifest['scope']+'; separately derived complete-pair orchestration acceptance','model':model,'planned_attempts':12},'cases':metric_rows})
            orchestration['verdict_basis']='Derived complete-pair orchestration acceptance; interrupted/missing-verdict attempts remain failures here only. Original recorded primary case.passed unchanged in primary groups and saved cases.'
            per_model[model]['orchestration']=orchestration
        result={'scope':manifest['scope'],'complete':len(records)==24 and all(r['orchestration_complete'] for r in records),
            'recorded_attempts':len(records),'planned_attempts':24,'unattempted_slots':24-len(records),'per_model':per_model,'cases':records,'plan_sha256':sha(root/'plan.json'),
            'historical_scores_unchanged':True,'pricing':None,'automatic_successor':False}
        baseline=load(Path(manifest['baseline_root'])/'aggregate.json');prior={(c['model_key'],c['task_id'],c['arm'],c['trial']):c for c in baseline['cases']}
        result['baseline_to_new_cells']=[{'model':r['model_key'],'task_id':r['task_id'],'arm':r['arm'],'baseline_passed':prior[(r['model_key'],r['task_id'],r['arm'],r['trial'])]['passed'],'new_primary_passed':r['passed'] if r['primary_verdict_recorded'] else None,'orchestration_complete':r['orchestration_complete']} for r in records]
        result['baseline_seal']=manifest['baseline_seal'];result['time_factor']=TIME_FACTOR
        write(root/'aggregate.json',result);return result
    def report(result):
        try:render_pdf(root,manifest,result);write(root/'report-status.json',{'pdf_ready':True,'complete':result['complete']});return True
        except Exception as error:write(root/'report-error.json',{'error_type':type(error).__name__,'benchmark_json_preserved':True,'pdf_ready':False});return False
    if a.worker is not None:
        if not 0<=a.worker<len(manifest['jobs']):raise ValueError('Invalid worker index')
        folder=root/'pairs'/('%02d'%a.worker);auth=load(folder/'authorization.json')
        if (not a.worker_token or auth!={'token':a.worker_token,'index':a.worker} or (folder/'cohort').exists() or (folder/'result.json').exists()
            or (root/'STOP').exists() or (loop/'STOP').exists() or clock()<=0):raise ValueError('Worker not authorized or already attempted/stopped')
        save_new(folder/'worker-claim.json',{'token':a.worker_token,'index':a.worker})
        job=manifest['jobs'][a.worker];profile=next(x for x in spec['model_profiles'] if x['key']==job['model']);candidate=spec['variants']['revised_plugin']
        common=json.loads(json.dumps(spec['common']));common.update(source_commit=candidate['source_commit'],wheel=candidate['wheel'],skill_source=candidate['skill_source'])
        common['mcp_server']['command']=candidate['command'];common['pi']['models']=profile['config'];common['model_selection']=profile['selection']
        run(root/'pairs'/('%02d'%a.worker)/'cohort',{arm:json.loads(json.dumps(common)) for arm in job['arms']},select_tasks(tasks,[job['task_id']]),
            FROZEN_SUMMARY,arms=tuple(job['arms']),availability_budget_s=60,task_protocol='ca16');return
    with locked(root):
        if not (root/'started.json').exists():
            if (root/'clock-seal.json').exists() or (root/'pairs').exists():raise ValueError('Missing prior new experiment clock; never reset')
            boot=Path('/proc/sys/kernel/random/boot_id');now=time.time()
            save_new(root/'started.json',{'started_unix':now,'deadline_unix':now+MAX_WALL_S,'started_monotonic':time.monotonic(),'boot_id':boot.read_text().strip() if boot.exists() else None,'authority':'Separate time-budget sensitivity8h; baseline and parent clocks unchanged'})
            save_new(root/'clock-seal.json',{'sha256':sha(root/'started.json')})
        clock()
        for index,job in enumerate(manifest['jobs']):
            folder=root/'pairs'/('%02d'%index);receipt=folder/'result.json'
            if receipt.exists():
                if not checked_result(folder,job)['complete']:raise ValueError('Interrupted/incomplete pair retained; no retry or automatic continuation')
                continue
            if folder.exists():
                emergency_cleanup(folder);report(summarize());raise ValueError('Unclosed prior pair retained; independent cleanup/review required, never retry')
            validate(manifest)
            if (loop/'STOP').exists() or (root/'STOP').exists():write(root/'status.json',{'state':'stopped_between_pairs','complete':False});report(summarize());return
            if clock()<2*manifest['task_seconds'][job['task_id']]+360:
                write(root/'status.json',{'state':'insufficient_new_experiment_deadline_for_full_pair','complete':False});report(summarize());return
            folder.mkdir(parents=True,exist_ok=False);save_new(folder/'started.json',{'started_unix':time.time(),'job':job});code=None;clean=None
            token=secrets.token_hex(32);save_new(folder/'authorization.json',{'token':token,'index':index})
            write(root/'status.json',{'state':'running_pair','completed_pairs':index,'current_model':job['model'],'current_task':job['task_id'],'arm_order':job['arms'],'recorded_attempts':summarize()['recorded_attempts'],'complete':False})
            try:code=run_process([sys.executable,str(script),'--root',str(root),'--worker',str(index),'--worker-token',token],folder/'worker.log',clock())
            finally:
                if code!=0:clean=emergency_cleanup(folder)
                summary=load(folder/'cohort/summary.json') if (folder/'cohort/summary.json').exists() else {'cases':[]}
                complete=(code==0 and complete_cases(folder,job))
                save_new(receipt,{'complete':complete,'worker_exit_code':code,'outer_cleanup':clean,'summary_sha256':sha(folder/'cohort/summary.json') if (folder/'cohort/summary.json').exists() else None});current=summarize()
                write(root/'status.json',{'state':'between_pairs' if complete else 'infrastructure_blocked','completed_pairs':index+int(complete),'recorded_attempts':current['recorded_attempts'],'last_model':job['model'],'last_task':job['task_id'],'complete':False})
                if not complete:report(current)
            if not complete:raise ValueError('Pair infrastructure/integrity incomplete; preserve all attempts and stop')
        result=summarize();write(root/'status.json',{'state':'complete_awaiting_review','complete':result['complete'],'automatic_successor':False})
        pdf_ready=report(result)
        write(root/'status.json',{'state':'complete_awaiting_review','complete':result['complete'],'recorded_attempts':result['recorded_attempts'],'pdf_ready':pdf_ready,'automatic_successor':False})
        print(json.dumps({'state':'complete_awaiting_review','recorded_attempts':result['recorded_attempts'],'per_model':{m:{a:g['passed'] for a,g in v['groups'].items()} for m,v in result['per_model'].items()}}))

if __name__=='__main__':main()
