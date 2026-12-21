"""DRAFT: SHA-bound, explicitly preapproved CA-19 final-candidate continuation.
Run only on Spark under a detached manager-owned job after policy review.
No policy fields are guessed, no phase retries, no fourth candidate or clock reset.
"""
import argparse, json, os, re, sys, time
from pathlib import Path

C3='45d6cdf9928664b4da7f63a12a9ce4c730b68af4'
EVALUATOR='51bc6b050d473a1d9a78fe4aa55443f4360f8a37'

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--policy',required=True);p.add_argument('--policy-sha256',required=True)
    mode=p.add_mutually_exclusive_group(required=True);mode.add_argument('--check',action='store_true');mode.add_argument('--run',action='store_true');a=p.parse_args()
    import hashlib
    def file_sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if not re.fullmatch('[0-9a-f]{64}',a.policy_sha256) or file_sha(a.policy)!=a.policy_sha256:raise ValueError('Exact manager-reviewed policy SHA required')
    policy=json.loads(Path(a.policy).read_text());sys.path.insert(0,policy['evaluator_source']);os.environ['PYTHONPATH']=policy['evaluator_source'];os.umask(0o077)
    from evaluation.multimodel.iteration import (load,sha,digest,save_new,locked,checked_plan,candidate_seal,model_seal,checked_candidate,
        outcomes,diagnostic_gate,reflect,register,remaining,run_process,emergency_cleanup)
    root=Path(policy['controller_root']).resolve();loop=Path(policy['original_loop']).resolve();spec_path=Path(policy['spec_path']);paired=Path(policy['paired_script'])
    root.mkdir(parents=True,exist_ok=True)
    def write(path,value):
        tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,indent=2,allow_nan=False)+'\n');tmp.replace(path)
    def status(state,**kw):write(root/'status.json',{'state':state,'policy_sha256':a.policy_sha256,'candidate_id':'03','candidate_commit':C3,'deadline_reset':False,**kw})
    def phase_receipt(folder):
        if sha(folder/'result.json')!=load(folder/'result-seal.json')['sha256']:raise ValueError('Phase receipt changed')
        return load(folder/'result.json')
    def record_phase(folder,value):
        save_new(folder/'result.json',value);save_new(folder/'result-seal.json',{'sha256':sha(folder/'result.json')})
    def verify():
        if (loop/'STOP').exists() or (root/'STOP').exists():raise InterruptedError('Explicit stop request; no new phase permitted')
        if file_sha(a.policy)!=a.policy_sha256 or sha(__file__)!=policy['controller_sha256']:raise ValueError('Controller/policy changed')
        if not all(policy.get(k) is True for k in ('manager_reviewed','helper_inference_finished','allow_candidate03','allow_paired_only_after_fixed_gate')):raise ValueError('Explicit bounded continuation approval missing')
        if policy.get('candidate_commit')!=C3 or policy.get('candidate_id')!='03' or policy.get('max_candidates')!=3:raise ValueError('Only the reviewed final candidate03 is allowed')
        plan,_=checked_plan(loop)
        if plan['evaluator']['commit']!=EVALUATOR or plan['max_wall_s']!=21600 or sha(loop/'plan.json')!=policy['original_plan_sha256'] or sha(loop/'started.json')!=policy['original_started_sha256']:raise ValueError('Original source/plan/six-hour clock changed')
        if sha(spec_path)!=policy['spec_sha256'] or sha(paired)!=policy['paired_script_sha256']:raise ValueError('Private spec/paired script changed')
        spec=load(spec_path);seal=candidate_seal(spec)
        if seal['candidate_commit']!=C3 or seal['wheel_sha256']!=policy['wheel_sha256'] or model_seal(spec)!=plan['models']:raise ValueError('Candidate/wheel/runtime/model identity differs')
        for item in policy['qualifications']:
            if not item['argv'] or not all(isinstance(x,str) and '\x00' not in x for x in item['argv']):raise ValueError('Use explicit argv strings')
            if item['script_path'] not in item['argv'] or sha(item['script_path'])!=item['script_sha256'] or not 0<item['timeout_s']<=1800:raise ValueError('Qualification script/budget changed')
        if not policy['qualifications'] or not all(policy[key] in policy['gates'] for key in ('core_gate','delivery_gate','completion_gate','macro_gate')):raise ValueError('All reviewed qualification roles must be declared')
        if policy['qualification_mode'] not in ('verify-existing','execute-reviewed'):raise ValueError('Choose one explicit qualification ownership mode')
        if policy['qualification_mode']=='verify-existing' and not policy['qualification_jobs']:raise ValueError('Declare all detached qualification jobs')
        for job in policy['qualification_jobs']:
            if sha(job['manifest_path'])!=job['manifest_sha256']:raise ValueError('Reviewed qualification job manifest changed')
        qualified=root/'phases/qualified/result.json'
        if qualified.exists():
            for path,value in phase_receipt(qualified.parent).get('value',{}).items():
                if sha(path)!=value:raise ValueError('Recorded qualification receipt changed')
        for item in policy['reviewed_closed_results']:
            path=loop/'candidates'/item['candidate']/'diagnostic'/item['model']/item['task_id']/'result.json'
            if sha(path)!=item['sha256']:raise ValueError('Previously reviewed CLOSED evidence changed')
        return plan,spec
    def run_phase(name,operation,timeout_s=None,cleanup_roots=()):
        plan,_=verify()
        folder=root/'phases'/name;receipt=folder/'result.json'
        if receipt.exists():
            saved=phase_receipt(folder)
            if saved.get('passed') is not True or saved['operation_sha256']!=digest(operation if isinstance(operation,list) else name):raise ValueError('Prior phase failed/changed; no retries')
            return saved.get('value')
        if folder.exists():raise ValueError('Interrupted phase retained; independent review required; never retry automatically')
        plan,_=verify();budget=remaining(loop,plan)
        if budget<=0 or (timeout_s is not None and budget<timeout_s+30):raise RuntimeError('Original wall allowance insufficient; no shortened qualification')
        targets=[Path(x).resolve() for x in cleanup_roots]
        for target in targets:
            if target.exists() or not target.is_relative_to(loop.parents[0]) or target==loop.parents[0] or target==loop:raise ValueError('Cleanup target must be a fresh explicit run/attempt subtree')
        folder.mkdir(parents=True);save_new(folder/'started.json',{'started_unix':time.time(),'operation_sha256':digest(operation if isinstance(operation,list) else name)})
        status('running_phase',phase=name,remaining_original_wall_s=budget);value=None;code=None;clean=[]
        try:
            if isinstance(operation,list):
                code=run_process(operation,folder/'private.log',timeout_s if timeout_s is not None else budget)
                if code:raise RuntimeError('Reviewed phase process failed; inspect private phase log')
            else:value=operation()
            for target in targets:
                if target.exists():
                    observation=emergency_cleanup(folder,target);clean.append(observation)
                    if not observation.get('passed') or observation.get('case_processes_alive_at_agent_exit'):raise RuntimeError('Phase left case processes; halt after scoped cleanup')
            record_phase(folder,{'passed':True,'operation_sha256':digest(operation if isinstance(operation,list) else name),'value':value,'cleanup':clean});return value
        except BaseException:
            for target in targets:
                if target.exists():clean.append(emergency_cleanup(folder,target))
            record_phase(folder,{'passed':False,'operation_sha256':digest(operation if isinstance(operation,list) else name),'exit_code':code,'cleanup':clean,'partial_evidence_preserved':True});raise
    def closed_integrity(candidate):
        rows=outcomes(loop,candidate,'diagnostic')
        if any(r.get('interrupted') or r.get('cleanup_passed') is not True or r.get('inputs_unchanged') is not True for r in rows):raise ValueError('Closed attempt integrity/cleanup ambiguity')
        return rows
    def reflection(candidate,conditional=False):
        rows=closed_integrity(candidate)
        if len(rows)!=8:raise ValueError('All eight slots must close before reflection')
        value=json.loads(json.dumps(policy['reflection_template']));value.update(manager_reviewed=True,no_hidden_answers=True,automatic_patch_application=False,
            preapproved_policy_sha256=a.policy_sha256,reviewed_closed_results=policy['reviewed_closed_results'],manual_review_of_all_bound_outcomes=False,
            review_scope=('Conditional policy/source review only; all C3 outcomes machine-bound, not retrospectively manually reviewed' if conditional else 'Only reviewed_closed_results were manually reviewed before approval; later Gemma rows are bound/preserved without claiming manual review'),
            automatically_bound_outcome_sha256={r['model']+'/'+r['task_id']:sha(loop/'candidates'/candidate/'diagnostic'/r['model']/r['task_id']/'result.json') for r in rows})
        if conditional:value.update(hypothesis='Frozen candidate03 satisfied the preapproved independent >=7/8+both-sentinels+all-integrity predicate; measure the same reserved known variants against native.',proposed_scope='No further product changes; only separately frozen paired measurement',conditional_gate_passed=diagnostic_gate(rows))
        request=root/('reflection-'+candidate+'-request.json');save_new(request,value);reflect(loop,candidate,request)
        return {'reflection_sha256':sha(loop/'candidates'/candidate/'reflection.json'),'all_outcomes_sha256':digest(rows),'manual_review_of_all_bound_outcomes':False}
    with locked(root):
        plan,spec=verify();seal=root/'policy-seal.json'
        if seal.exists():
            if load(seal)['sha256']!=a.policy_sha256:raise ValueError('Controller root belongs to another policy')
        else:save_new(seal,{'sha256':a.policy_sha256})
        if a.check:status('checked_not_launched',remaining_original_wall_s=remaining(loop,plan));print(json.dumps({'state':'checked_not_launched'}));return
        try:
            status('waiting_for_candidate02')
            while True:
                plan,_=verify();rows=closed_integrity('02');job=load(policy['candidate02_job_status'])
                if len(rows)==8 and job.get('state')=='succeeded':break
                if len(rows)>8 or job.get('state') not in ('running','queued'):raise ValueError('Candidate02 partial/infrastructure ambiguity; no continuation')
                if remaining(loop,plan)<=0:raise RuntimeError('Original wall allowance exhausted while waiting')
                time.sleep(min(30,remaining(loop,plan)))
            ref02=run_phase('reflection02',lambda:reflection('02'))
            if sha(loop/'candidates/02/reflection.json')!=ref02['reflection_sha256'] or digest(outcomes(loop,'02','diagnostic'))!=ref02['all_outcomes_sha256']:raise ValueError('Bound candidate02 reflection/outcomes changed')
            if policy['qualification_mode']=='execute-reviewed':
                for index,item in enumerate(policy['qualifications']):run_phase('qualify-%02d'%index,item['argv'],item['timeout_s'],item['cleanup_roots'])
            else:
                while True:
                    plan,_=verify();states=[load(job['status_path']).get('state') for job in policy['qualification_jobs']]
                    if all(state=='succeeded' for state in states):break
                    if any(state not in ('running','queued','succeeded') for state in states) or remaining(loop,plan)<=0:raise ValueError('Existing qualification failed/ambiguous or original deadline exhausted')
                    status('waiting_for_reviewed_qualification_jobs');time.sleep(min(30,remaining(loop,plan)))
            def gate_receipt():
                gates={}
                for path in policy['gates']:
                    gate=load(path)
                    if gate.get('passed') is not True or gate.get('candidate_commit')!=C3 or gate.get('wheel_sha256')!=policy['wheel_sha256']:raise ValueError('Exact candidate qualification gate failed')
                    if path in policy.get('qualified_gate_sha256',{}) and sha(path)!=policy['qualified_gate_sha256'][path]:raise ValueError('Reviewed completed gate changed')
                    gates[path]=sha(path)
                return gates
            run_phase('qualified',gate_receipt)
            def registration():
                ids=sorted(p.parent.name for p in (loop/'candidates').glob('*/candidate.json'))
                if ids!=['01','02']:raise ValueError('Candidate pool changed; final slot cannot be duplicated')
                return register(loop,spec_path,policy['core_gate'],policy['delivery_gate'])
            run_phase('registered03',registration);checked_candidate(loop,'03',plan)
            release=root/'release03.json'
            if not release.exists():save_new(release,{'helper_inference_finished':True,'candidate_frozen':True,'candidate_commit':C3,'preapproved_policy_sha256':a.policy_sha256})
            python=spec['variants']['revised_plugin']['command'];command=[python,'-m','evaluation.multimodel.iteration','run','--root',str(loop),'--candidate','03','--phase','diagnostic','--release',str(release)]
            run_phase('diagnostic03',command,cleanup_roots=[str(loop/'candidates/03/diagnostic'),str(loop/'candidates/03/suite-temporary')])
            rows=closed_integrity('03')
            if len(rows)!=8:raise ValueError('Candidate03 partial cohort; retain all slots and halt')
            predicate=diagnostic_gate(rows);write(root/'final-candidate-predicate.json',{'passed':predicate,'outcomes_sha256':digest(rows),'definition':'>=7/8 unchanged primary accepts, both sentinels, all input/cleanup integrity','policy_sha256':a.policy_sha256,'manually_reviewed_outcomes':False})
            if not predicate:status('stopped_target_unmet',candidate03_complete=True,fixed_gate_passed=False,automatic_successor=False);return
            ref03=run_phase('reflection03-policy',lambda:reflection('03',conditional=True))
            if sha(loop/'candidates/03/reflection.json')!=ref03['reflection_sha256'] or digest(rows)!=ref03['all_outcomes_sha256']:raise ValueError('Bound candidate03 reflection/outcomes changed')
            paired_release=root/'paired-release.json'
            if not paired_release.exists():save_new(paired_release,{'helper_inference_finished':True,'candidate_frozen':True,'candidate_commit':C3,'paired_experiment_approved':True,'preapproved_policy_sha256':a.policy_sha256})
            paired_root=Path(policy['paired_root']).resolve()
            run_phase('paired-freeze',[python,str(paired),'--freeze','--root',str(paired_root),'--loop',str(loop),'--candidate','03','--release',str(paired_release)],120)
            run_phase('paired-run',[python,str(paired),'--run','--root',str(paired_root)],cleanup_roots=[str(paired_root/'pairs')])
            aggregate=load(paired_root/'aggregate.json');status('paired_complete_awaiting_review' if aggregate.get('complete') else 'paired_incomplete_target_unestablished',paired_complete=aggregate.get('complete') is True,paired_aggregate_sha256=sha(paired_root/'aggregate.json'),comparative_efficacy_claim=False,automatic_successor=False)
        except BaseException as error:
            status('halted_review_required',error_type=type(error).__name__,partial_evidence_preserved=True,no_retries=True,automatic_successor=False);raise

if __name__=='__main__':main()
