"""Manager-reviewed, separately frozen CA-19 known-variant native/revised comparison.
Draft only. Run --freeze after the eight-case gate/reflection; --run is explicit.
Never changes evaluator source, original loop plan, scientific scores or budgets.
"""
import argparse, hashlib, json, os
from pathlib import Path
import subprocess, sys, time

EVALUATOR = Path('/home/ldq/Work/AutoCARP/campaigns/ca19-swarm-evaluator1')
EVALUATOR_COMMIT = '51bc6b050d473a1d9a78fe4aa55443f4360f8a37'

def total(value,decimals=False):
    return 'unknown' if value is None else str(round(value,2) if decimals else value)

def render_pdf(root,manifest,result):
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle
    styles=getSampleStyleSheet();story=[Paragraph('CA-19 paired known-variant comparison',styles['Title']),Paragraph(manifest['scope'],styles['BodyText']),Spacer(1,12)]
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
    p.add_argument('--root',required=True);p.add_argument('--loop');p.add_argument('--candidate',default='01');p.add_argument('--release')
    action=p.add_mutually_exclusive_group(required=True);action.add_argument('--freeze',action='store_true');action.add_argument('--run',action='store_true');action.add_argument('--worker',type=int)
    a=p.parse_args();sys.path.insert(0,str(EVALUATOR))
    from evaluation.multimodel.iteration import (checked_plan,checked_candidate,diagnostic_gate,outcomes,locked,load,sha,save_new,
        select_tasks,all_tasks,CONFIRMATION,remaining,run_process,emergency_cleanup,digest)
    from evaluation.multimodel.original import FROZEN_SUMMARY
    from evaluation.multimodel.run import run
    from evaluation.reliability.metrics import compare,event_usage
    from evaluation.ca09.benchmark import events as parse_events
    root=Path(a.root).resolve();script=Path(__file__).resolve()
    def write(path,value):
        tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,indent=2,allow_nan=False)+'\n');tmp.replace(path)
    def reservation(manifest):
        return {'candidate':'paired-confirmation:'+manifest['candidate_id'],'mode':'separate-native-revised','candidate_id':manifest['candidate_id'],
                'candidate_commit':manifest['candidate_commit'],'experiment_root':str(root),'plan_sha256':sha(root/'plan.json'),'wrapper_sha256':manifest['wrapper_sha256']}
    def validate(manifest,require_reservation=True):
        if sha(script)!=manifest['wrapper_sha256'] or sha(root/'plan.json')!=load(root/'plan-seal.json')['sha256']:raise ValueError('Frozen wrapper/plan changed')
        loop=Path(manifest['original_loop']);plan,tasks=checked_plan(loop);record,spec=checked_candidate(loop,manifest['candidate_id'],plan)
        if (plan['evaluator']['commit']!=EVALUATOR_COMMIT or sha(loop/'plan.json')!=manifest['original_plan_sha256']
            or sha(loop/'started.json')!=manifest['original_started_sha256'] or sha(loop/'candidates'/manifest['candidate_id']/'candidate.json')!=manifest['candidate_record_sha256']
            or record['spec_sha256']!=manifest['spec_sha256'] or plan['models']!=manifest['model_seal'] or plan['data']!=manifest['input_reference_seal']):raise ValueError('Original source/model/data/candidate seal changed')
        release=load(manifest['release_path'])
        if (sha(manifest['release_path'])!=manifest['release_sha256'] or release.get('helper_inference_finished') is not True or release.get('candidate_frozen') is not True
            or release.get('paired_experiment_approved') is not True or release.get('candidate_commit')!=record['seal']['candidate_commit']):raise ValueError('Explicit matched-experiment release missing/changed')
        if not diagnostic_gate(outcomes(loop,manifest['candidate_id'],'diagnostic')):raise ValueError('Complete passing eight-case diagnostic required')
        reflection=loop/'candidates'/manifest['candidate_id']/'reflection.json'
        if not reflection.exists() or sha(reflection)!=manifest['reflection_sha256']:raise ValueError('Reviewed diagnostic reflection changed')
        if load(reflection).get('diagnostic_results_sha256')!=digest(outcomes(loop,manifest['candidate_id'],'diagnostic')):raise ValueError('Reflection does not bind current closed diagnostic records')
        choice=loop/'confirmation-choice.json'
        if choice.exists():
            if load(choice)!=reservation(manifest):raise ValueError('Another confirmation path already reserved')
        elif require_reservation:raise ValueError('Paired confirmation reservation missing')
        return loop,plan,record,spec,select_tasks(tasks,manifest['tasks'])
    if a.freeze:
        if not a.loop or not a.release:p.error('--freeze requires --loop and --release')
        loop=Path(a.loop).resolve();plan,tasks=checked_plan(loop);record,spec=checked_candidate(loop,a.candidate,plan)
        if plan['evaluator']['commit']!=EVALUATOR_COMMIT or not diagnostic_gate(outcomes(loop,a.candidate,'diagnostic')):raise ValueError('Wrong evaluator or diagnostic gate not passed')
        reflection=loop/'candidates'/a.candidate/'reflection.json'
        if not reflection.exists():raise ValueError('Manager-reviewed reflection required')
        tasks=select_tasks(tasks,CONFIRMATION);jobs=[]
        for model in ('ergo','gemma31b'):
            for i,t in enumerate(tasks):jobs.append({'model':model,'task_id':t['id'],'arms':['native','revised_plugin'] if i%2==0 else ['revised_plugin','native']})
        manifest={'schema_version':1,'work_item':'CA-19','scope':'Separate contemporaneous paired comparison on reserved KNOWN original variants; not unseen/held out or a replacement historical baseline',
            'wrapper_sha256':sha(script),'evaluator_commit':EVALUATOR_COMMIT,'original_loop':str(loop),'original_plan_sha256':sha(loop/'plan.json'),
            'original_started_sha256':sha(loop/'started.json'),'deadline_unix':load(loop/'started.json')['deadline_unix'],'deadline_reset':False,
            'candidate_id':a.candidate,'candidate_commit':record['seal']['candidate_commit'],'candidate_record_sha256':sha(loop/'candidates'/a.candidate/'candidate.json'),
            'spec_sha256':record['spec_sha256'],'model_seal':plan['models'],'input_reference_seal':plan['data'],'grader_seal':plan['graders'],
            'tasks':list(CONFIRMATION),'task_sha256':{t['id']:digest(t) for t in tasks},'prompt_sha256':{t['id']:plan['prompt_sha256'][t['id']] for t in tasks},
            'task_seconds':{t['id']:t['seconds'] for t in tasks},'tools':120,'repeated_calls':8,'trials':1,'planned_attempts':24,'jobs':jobs,
            'reflection_sha256':sha(reflection),'release_path':str(Path(a.release).resolve()),'release_sha256':sha(a.release),
            'supersedes_unstarted_revised_only_confirmation':True,'historical_scores_unchanged':True,'automatic_retries':False,'automatic_candidate_changes':False,
            'manual_actor_help':False,'automatic_successor':False,'pricing':None,'effect_scope':'Descriptive per-model matched outcomes/costs; no promised significant edge or independent-problem significance claim'}
        with locked(loop):
            if (loop/'confirmation-choice.json').exists():raise ValueError('Another confirmation path already reserved')
            root.mkdir(parents=True,exist_ok=False);save_new(root/'plan.json',manifest);save_new(root/'plan-seal.json',{'sha256':sha(root/'plan.json')})
            validate(manifest,require_reservation=False);save_new(loop/'confirmation-choice.json',reservation(manifest))
        print(json.dumps({'state':'frozen_reserved_not_launched','planned_attempts':24,'plan_sha256':sha(root/'plan.json')}));return
    manifest=load(root/'plan.json');loop,plan,record,spec,tasks=validate(manifest)
    def summarize():
        records=[]
        for folder in sorted((root/'pairs').glob('*')):
            summary=folder/'cohort/summary.json'
            index=int(folder.name);job=manifest['jobs'][index];receipt=load(folder/'result.json') if (folder/'result.json').exists() else None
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
            'recorded_attempts':len(records),'planned_attempts':24,'per_model':per_model,'cases':records,'plan_sha256':sha(root/'plan.json'),
            'historical_scores_unchanged':True,'pricing':None,'automatic_successor':False}
        write(root/'aggregate.json',result);return result
    if a.worker is not None:
        job=manifest['jobs'][a.worker];profile=next(x for x in spec['model_profiles'] if x['key']==job['model']);candidate=spec['variants']['revised_plugin']
        common=json.loads(json.dumps(spec['common']));common.update(source_commit=candidate['source_commit'],wheel=candidate['wheel'],skill_source=candidate['skill_source'])
        common['mcp_server']['command']=candidate['command'];common['pi']['models']=profile['config'];common['model_selection']=profile['selection']
        run(root/'pairs'/('%02d'%a.worker)/'cohort',{arm:json.loads(json.dumps(common)) for arm in job['arms']},select_tasks(tasks,[job['task_id']]),
            FROZEN_SUMMARY,arms=tuple(job['arms']),availability_budget_s=60,task_protocol='ca16');return
    with locked(loop),locked(root):
        for index,job in enumerate(manifest['jobs']):
            folder=root/'pairs'/('%02d'%index);receipt=folder/'result.json'
            if receipt.exists():
                if not load(receipt)['complete']:raise ValueError('Interrupted/incomplete pair retained; no retry or automatic continuation')
                continue
            if folder.exists():
                emergency_cleanup(folder);summarize();raise ValueError('Unclosed prior pair retained; independent cleanup/review required, never retry')
            validate(manifest)
            if (loop/'STOP').exists() or (root/'STOP').exists():write(root/'status.json',{'state':'stopped_between_pairs','complete':False});summarize();return
            if remaining(loop,plan)<2*manifest['task_seconds'][job['task_id']]+360:
                write(root/'status.json',{'state':'insufficient_original_deadline_for_full_pair','complete':False});summarize();return
            folder.mkdir(parents=True,exist_ok=False);save_new(folder/'started.json',{'started_unix':time.time(),'job':job});code=None;clean=None
            write(root/'status.json',{'state':'running_pair','completed_pairs':index,'current_model':job['model'],'current_task':job['task_id'],'arm_order':job['arms'],'recorded_attempts':summarize()['recorded_attempts'],'complete':False})
            try:code=run_process([sys.executable,str(script),'--root',str(root),'--worker',str(index)],folder/'worker.log',remaining(loop,plan))
            finally:
                if code!=0:clean=emergency_cleanup(folder)
                summary=load(folder/'cohort/summary.json') if (folder/'cohort/summary.json').exists() else {'cases':[]}
                complete=(code==0 and len(summary['cases'])==2 and all(c.get('checks',{}).get('inputs_unchanged') is True and c.get('execution_integrity',{}).get('cleanup_passed') is True for c in summary['cases']))
                save_new(receipt,{'complete':complete,'worker_exit_code':code,'outer_cleanup':clean});current=summarize()
                write(root/'status.json',{'state':'between_pairs' if complete else 'infrastructure_blocked','completed_pairs':index+int(complete),'recorded_attempts':current['recorded_attempts'],'last_model':job['model'],'last_task':job['task_id'],'complete':False})
            if not complete:raise ValueError('Pair infrastructure/integrity incomplete; preserve all attempts and stop')
        result=summarize();write(root/'status.json',{'state':'complete_awaiting_review','complete':result['complete'],'automatic_successor':False})
        pdf_ready=False
        try:render_pdf(root,manifest,result);pdf_ready=True
        except Exception as error:write(root/'report-error.json',{'error_type':type(error).__name__,'benchmark_json_preserved':True,'pdf_ready':False})
        write(root/'status.json',{'state':'complete_awaiting_review','complete':result['complete'],'recorded_attempts':result['recorded_attempts'],'pdf_ready':pdf_ready,'automatic_successor':False})
        print(json.dumps({'state':'complete_awaiting_review','recorded_attempts':result['recorded_attempts'],'per_model':{m:{a:g['passed'] for a,g in v['groups'].items()} for m,v in result['per_model'].items()}}))

if __name__=='__main__':main()
