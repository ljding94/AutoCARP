"""Sequential, paired, checkpointed attempts; no automatic retries or hidden help."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import time
from urllib.parse import urlsplit

from evaluation.ca09.benchmark import command_for,events
from evaluation.ca09.bounded import run as bounded_run,Limits,artifact_version
from evaluation.ca09.access import uses_plugin
from evaluation.ca09.health import check as model_check,ModelUnavailable
from evaluation.remote.campaign import runtime_identity


def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);temporary=path.with_suffix(path.suffix+'.tmp')
    temporary.write_text(json.dumps(value,indent=2,allow_nan=False)+'\n');temporary.replace(path)


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def schedule(tasks,trials=3):
    return [(task,trial,arm) for trial in range(1,trials+1) for i,task in enumerate(tasks)
            for arm in (('native','autocarp') if (i+trial)%2 else ('autocarp','native'))]


def endpoint_for(spec):
    models=json.loads(Path(spec['pi']['models']).read_text())
    endpoint=models['providers']['ergo-local']['baseUrl'];host=urlsplit(endpoint).hostname
    if host!='localhost' and not ipaddress.ip_address(host).is_private:raise ValueError('Local/private Ergo only; no cloud fallback')
    return endpoint


class Availability:
    def __init__(self,endpoint,path,budget=21600):self.endpoint=endpoint;self.path=Path(path);self.budget=budget;self.spent=0;self.pauses=[]
    def wait(self):
        start=None
        while True:
            try:
                model_check(self.endpoint)
                if start is not None:
                    elapsed=time.monotonic()-start;self.spent+=elapsed;self.pauses[-1].update(state='restored',duration_s=elapsed)
                    write(self.path,{'paused':False,'spent_s':self.spent,'pauses':self.pauses})
                return
            except ModelUnavailable:
                if start is None:
                    start=time.monotonic();self.pauses.append({'state':'waiting','started_unix':time.time(),'between_attempts_only':True})
                elapsed=time.monotonic()-start
                write(self.path,{'paused':True,'spent_s':self.spent+elapsed,'pauses':self.pauses})
                if self.spent+elapsed>=self.budget:raise RuntimeError('Ergo availability pause budget exhausted; no attempts retried')
                time.sleep(min(30,self.budget-self.spent-elapsed))


def input_hashes(tasks):
    paths={Path(value).resolve() for task in tasks for value in task['inputs'].values()}
    files={f for p in paths for f in ([p] if p.is_file() else p.rglob('*')) if f.is_file()}
    return {str(f):sha(f) for f in sorted(files)}


def completion_prompt(command):
    """Replace the legacy launcher's answer.json instruction for both arms."""
    from evaluation.ca09.suite import COMMON
    if not command or command[-1]!=COMMON:raise ValueError('Unexpected host prompt; refuse an inconsistent completion contract')
    return [*command[:-1], 'Read task.md, reference.md, completion-contract.md, response-schema.json and required-units.json. Complete the exact request in this fresh workspace. Write completion.json with the actual measurement, raw-output, plot, snapshot and report bindings described there. Use the installed tools available to your arm. Preserve inputs and all failed attempts; do not inspect graders, hidden references or other cases. This model is text-only; inspect figures and PDF metadata using Python. Finish only after all requested work has stopped and evidence is complete. Report unsupported or incomplete work honestly. No user assistance is available.']


def run(root,spec,tasks,availability,trials=3,pilot=False,progress=None):
    from evaluation.reliability.verify import grade
    root=Path(root).resolve();root.mkdir(parents=True,exist_ok=False)
    config=root/'config';config.mkdir();spec=json.loads(json.dumps(spec))
    shutil.copy2(spec['pi']['models'],config/'models.json');spec['pi']['models']=str(config/'models.json')
    shutil.copytree(Path(spec['skill_source'])/'skills',config/'skills');spec['skill_source']=str(config)
    identity=runtime_identity(spec,Path(__file__).resolve().parents[2]);inputs=input_hashes(tasks)
    refs={task['references_root'] for task in tasks}
    reference_hashes={str(Path(r)/n):sha(Path(r)/n) for r in refs for n in ('expected.json','provenance.json')}
    skills={str(p.relative_to(config)):sha(p) for p in (config/'skills').rglob('*') if p.is_file()}
    protocol={'protocol_version':5,'scope':'unscored_separate_pilot' if pilot else 'CA-18 prospective reliability comparison',
        'created_unix':time.time(),'evaluator_commit':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
        'source_diff_sha256':hashlib.sha256(subprocess.check_output(['git','diff','HEAD'])).hexdigest(),
        'source_commit':spec['source_commit'],'wheel_sha256':sha(spec['wheel']),'runtime_identity':identity,
        'model':'ergo-local/ergo','model_configuration_sha256':sha(spec['pi']['models']),
        'model_endpoint':endpoint_for(spec),'model_limitation':'Server advertises ergo; weights/hardware are not independently attested.',
        'hosts':{'pi':subprocess.check_output([spec['pi']['binary'],'--version'],text=True,env={**os.environ,'PATH':os.pathsep.join(spec['host_bin_dirs'])+':'+os.environ.get('PATH','')}).strip()},
        'machine':{'platform':platform.platform(),'architecture':platform.machine(),'cpus':os.cpu_count()},
        'arms':['native','autocarp'],'trials':trials,'preflight':pilot,'tasks':tasks,'planned_attempts':len(tasks)*trials*2,
        'per_task_seconds':{t['id']:t['seconds'] for t in tasks},'skill_hashes':skills,'input_hashes':inputs,'reference_hashes':reference_hashes,
        'order':'Alternate first arm by task/trial; all attempts sequential. Both arms have the same per-task budget.',
        'manual_interventions':0,'automatic_retries':False,'max_tools_per_attempt':120,'identical_calls_without_progress_limit':8,
        'primary_outcome':'Scientific and deliverable acceptance including raw-source/clock checks. Tool adoption is a separate measurement, never a treatment pass requirement.',
        'numerical_tolerances':{'APD_ms':.11,'Vm_mV':.001,'calcium_uM':.000001,'CV_m_per_s':.0002,'counts_and_booleans':'exact'},
        'limitations':['Common installed snapshot wrapper compatibility gate OPENCARP_PARAM_COMPARE=0 is set for both arms before timing; no installed source edit or physics change.',
            'The explicit completion registry and public contract are supplied to both arms before timing; native JSON and renderer choices accepted.',
            'At least 44/54 complete AutoCARP outcomes are required for the 80% target; native performance is measured, never prescribed.',
            'One Pi/local Ergo configuration and prepared simulator/anatomy; no multi-host, fresh-install or physiological validity claim.',
            '18 parameterized tasks belong to six related families. Repetitions and variants are correlated; report family outcomes and descriptive paired contrasts, not 108 independent scientific problems.',
            'Full saved voltage and bench arrays are checked against pinned upstream references. Numerical equivalence at one configuration does not establish mesh/time convergence.',
            'Both arms receive the same task/report schema, raw inputs, shared Python including ReportLab/Pillow, pinned upstream sources, tools and budget. Treatment additionally receives AutoCARP skill suite/MCP/CLI.',
            'Linux Landlock denies project graders/answer keys/other cases and denies AutoCARP runtime to native. Network and host filesystem outside the project are not hermetic.',
            'Paused model outages occur only between attempts with a six-hour total availability budget. In-flight failures/timeouts remain recorded without retry. Final rates require human scientific/visual review.']}
    write(root/'protocol.json',protocol);write(root/'input-fingerprints.json',inputs)
    evaluator_files={str(p):sha(p) for folder in ('evaluation','src') for p in Path(__file__).resolve().parents[2].joinpath(folder).rglob('*.py')}
    protocol['evaluator_source_sha256']=evaluator_files
    write(root/'protocol.json',protocol)
    results=[];started=time.monotonic();wall=time.time();plan=schedule(tasks,trials)
    write(root/'run-status.json',{'state':'running','planned':len(plan),'completed':0})
    try:
        for task,trial,arm in plan:
            availability.wait()
            if abs((time.time()-wall)-(time.monotonic()-started))>5:raise RuntimeError('Clock jump/suspension invalidated timing; campaign stopped')
            if any(sha(p)!=h for p,h in evaluator_files.items()):raise RuntimeError('Frozen evaluator source changed')
            if runtime_identity(spec)!=identity:raise RuntimeError('Installed candidate changed')
            if any(sha(p)!=h for p,h in reference_hashes.items()):raise RuntimeError('Reference manifest changed')
            case=root/'pi'/task['id']/f'trial-{trial}'/arm;case.mkdir(parents=True,exist_ok=False)
            write(root/'active.json',{'task_id':task['id'],'trial':trial,'arm':arm,'started_unix':time.time(),'seconds':task['seconds']})
            if progress:progress('running',len(results),len(plan),task['id'],arm)
            workspace,command,env=command_for(spec,case,task,'pi',arm)
            command=completion_prompt(command)
            from evaluation.reliability.contract import write_contract
            write_contract(workspace,task)
            with (workspace/'reference.md').open('a') as note:note.write('\nFor calibration use the pinned tutorial run.py; it explicitly passes --tol 0.0001 to tuneCV. Bare tuneCV defaults are not the requested protocol.\n')
            if platform.system()!='Linux':raise RuntimeError('CA-18 requires the recorded Spark Linux isolation adapter')
            plugin_file=next(Path(spec['mcp_server']['command']).parent.parent.glob('lib/python*/site-packages/autocarp/mcp_server.py'))
            probes=[]
            for label,target,allowed in (('plugin',plugin_file,arm=='autocarp'),('hidden_reference',Path(task['references_root'])/'expected.json',False),('new_grader',Path(__file__).with_name('verify.py'),False)):
                code_probe=subprocess.run([*command[:3],'/bin/cat',str(target)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode
                probes.append({'target':label,'expected_readable':allowed,'passed':(code_probe==0)==allowed})
            write(case/'isolation-probes.json',probes)
            if not all(p['passed'] for p in probes):raise RuntimeError('Native/plugin/reference isolation check failed')
            write(case/'launch.json',{'command':command,'cwd':str(workspace),'seconds':task['seconds']})
            case_wall=time.time();case_mono=time.monotonic()
            termination=bounded_run(command,workspace,env,case/'events.jsonl',case/'stderr.log',Limits(seconds=task['seconds'],tools=120,repeated_calls=8),ready=lambda:False,progress=lambda:artifact_version(workspace))
            elapsed=time.time()-case_wall;awake=time.monotonic()-case_mono
            code=124 if termination['stop_reason']=='time_limit' else termination['exit_code']
            timing={'exit_code':code,'actual_process_exit_code':termination['exit_code'],'duration_wall_s':elapsed,'duration_monotonic_s':awake,'clock_gap_s':elapsed-awake,'suspension_or_clock_jump':termination['stop_reason']=='clock_gap' or abs(elapsed-awake)>5}
            write(case/'timing.json',timing)
            from evaluation.reliability.cleanup import cleanup
            cleanup_result=cleanup(workspace)
            write(case/'cleanup.json',cleanup_result)
            calls,usage,parsed=events('pi',case/'events.jsonl');result=grade(task,workspace)
            result=json.loads(json.dumps(result,default=lambda x:x.item(),allow_nan=False))
            timing=json.loads((case/'timing.json').read_text())
            result['native_unaided_diagnostic']=not uses_plugin(calls) if arm=='native' else None
            result['checks'].update(project_isolation_selftest=True,
                agent_finished=code==0 and parsed['completed'],no_live_case_processes=cleanup_result['passed'] and not cleanup_result['case_processes_alive_at_agent_exit'],valid_timing=not timing['suspension_or_clock_jump'])
            result['plot_artifacts']={}
            try:
                from evaluation.reliability.registry import EvidenceRegistry
                registry=EvidenceRegistry(workspace,task['inputs'].values())
                result['plot_artifacts']={key:str(registry.file(path).relative_to(workspace)) for key,path in registry.data['plot'].items()}
            except (ValueError,OSError):pass
            result['failure_class']=('accepted' if all(result['checks'].values()) else 'timed_out' if code==124 else 'agent_incomplete' if not result['checks']['agent_finished'] else 'scientific_or_deliverable_mismatch')
            if termination['stop_reason'] in ('tool_limit','repeated_call_without_artifact_progress'):result['failure_class']=termination['stop_reason']
            result['termination']=termination
            result.update(passed=all(result['checks'].values()),host='pi',arm=arm,trial=trial,task_id=task['id'],family=task['family'],scale=task['scale'],title=task['title'],duration_s=elapsed,timing=timing,tool_calls=len(calls),usage=usage,exit_code=code,interventions=0,plugin_adoption=uses_plugin(calls),case_path=str(case.relative_to(root)))
            write(case/'verification.json',result);write(case/'tool-calls.json',calls);write(case/'answer-and-trace.json',{'final_message':parsed['final_message'],'completed':parsed['completed']})
            results.append(result);write(root/'summary.json',{'protocol':protocol,'cases':results});write(root/'run-status.json',{'state':'running','completed':len(results),'planned':len(plan)})
            print(json.dumps({k:result[k] for k in ('task_id','arm','trial','passed','duration_s','tool_calls')}),flush=True)
            if not result['checks']['valid_timing']:raise RuntimeError('Invalid case timing')
        reference_files_intact=all(sha(Path(r)/name)==digest for r in refs for name,digest in json.loads((Path(r)/'provenance.json').read_text()).get('artifacts',{}).items())
        intact=reference_files_intact and input_hashes(tasks)==inputs and runtime_identity(spec)==identity and all(sha(p)==h for p,h in reference_hashes.items())
        if not intact:raise RuntimeError('Input/runtime/reference integrity check failed')
        write(root/'input-integrity.json',{'passed':True,'sources':inputs,'reference_hashes':reference_hashes,'runtime_unchanged':True})
        for result in results:
            result['checks']['inputs_unchanged']=True;result['passed']=all(result['checks'].values());write(root/result['case_path']/'verification.json',result)
        write(root/'summary.json',{'protocol':protocol,'cases':results});write(root/'run-status.json',{'state':'complete_awaiting_review','completed':len(results),'planned':len(plan),'elapsed_s':time.monotonic()-started})
        return results
    except Exception as error:
        write(root/'summary.json',{'protocol':protocol,'cases':results});write(root/'run-status.json',{'state':'infrastructure_blocked','completed':len(results),'planned':len(plan),'error':type(error).__name__+': '+str(error)[:900]})
        raise
