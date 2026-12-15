"""Five-minute development checks. Research efficacy uses the separate full study."""
import argparse
import json
import time
from pathlib import Path
from evaluation.ca09.bounded import Limits,artifact_version,run,complete_events

QUICK_TASKS=('cell-execute','tissue-speed','organ-geometry','organ-activation')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('spec','output','references','mesh','sheet'):p.add_argument('--'+name,required=True)
    p.add_argument('--host',choices=['pi','opencode'],default='pi');p.add_argument('--compare',action='store_true')
    p.add_argument('--tasks',help='Optional comma-separated subset for a focused development check')
    a=p.parse_args();start=time.monotonic();wall_start=time.time();budget=600 if a.compare else 300
    # Heavy optional imports are needed only for actual model checks.
    from evaluation.ca09 import benchmark as b
    from evaluation.ca09.suite import prepare_tasks,grade
    from evaluation.ca09.health import check as check_model,ModelUnavailable
    from evaluation.ca09.access import uses_plugin
    root=Path(a.output).resolve()
    if root.exists():p.error('Use a fresh output directory')
    root.mkdir(parents=True);spec=json.loads(Path(a.spec).read_text())
    from urllib.parse import urlsplit
    import ipaddress
    models=json.loads(Path(spec['pi']['models']).read_text());endpoint=models['providers']['ergo-local']['baseUrl']
    hostname=urlsplit(endpoint).hostname
    if hostname!='localhost' and not ipaddress.ip_address(hostname).is_private:raise ValueError('Local Ergo is required')
    if endpoint.rstrip('/')!=spec['opencode']['base_url'].rstrip('/'):raise ValueError('Host endpoints differ')
    tasks=prepare_tasks(a.references,a.mesh,a.sheet,Path(spec['mcp_server']['env']['AUTOCARP_OPENCARP_ROOT'])/'share/examples')
    tasks=[t for t in tasks if t['id'] in QUICK_TASKS]
    if a.tasks:
        selected=set(a.tasks.split(','))
        if not selected<=set(QUICK_TASKS):p.error('Quick checks support: '+','.join(QUICK_TASKS))
        tasks=[t for t in tasks if t['id'] in selected]
    arms=['native','autocarp'] if a.compare else ['autocarp'];results=[]
    b.write(root/'protocol.json',{'mode':'bounded development check','efficacy_study':False,
        'tasks':[t['id'] for t in tasks],'host':a.host,'arms':arms,'budget_s':budget,
        'case_limits':{'seconds':60,'tools':30,'repeated_calls':4},
        'acceptance':'Independent requested numerical/artifact checks. A verified artifact can stop the agent before its final chat response. Agent completion is recorded separately.',
        'limitations':'One development attempt, existing reference data, fresh execution only in cell-execute. This is not the full multiscale efficacy study.'})
    def summary(state,error=None):
        value={'mode':'development; not efficacy evidence','state':state,'budget_s':budget,
            'duration_s':time.monotonic()-start,'planned_cases':len(tasks)*len(arms),'cases':results}
        if error:value['error']=str(error)
        b.write(root/'summary.json',value)
    summary('running')
    for i,task in enumerate(tasks):
        for arm in (arms if i%2==0 else list(reversed(arms))):
            if abs((time.time()-wall_start)-(time.monotonic()-start))>5:
                summary('clock_gap');raise SystemExit('Machine pause invalidated this development check')
            remaining=budget-max(time.monotonic()-start,time.time()-wall_start)
            if remaining<2:break
            try:check_model(spec['opencode']['base_url'])
            except ModelUnavailable as error:
                summary('model_unavailable',error);raise SystemExit(str(error))
            case=root/task['id']/arm;case.mkdir(parents=True)
            workspace,command,env=b.command_for(spec,case,task,a.host,arm)
            command[-1]+='\nThis is a bounded development check. The evaluator will stop the session once valid requested artifacts are ready. Write the requested files promptly; avoid additional work beyond this task.\n'
            cached_version=None;cached_result=None;cached_ready=False
            def ready():
                nonlocal cached_version,cached_result,cached_ready
                version=artifact_version(workspace)
                if version!=cached_version:
                    cached_version=version;cached_result=grade(task,workspace)
                    cached_ready=bool(cached_result['passed'])
                    # A PNG writer must have completed the final chunk.
                    for name,relative in cached_result.get('plot_artifacts',{}).items():
                        if name.endswith('.png') and not (workspace/relative).read_bytes().endswith(b'\x00\x00\x00\x00IEND\xaeB`\x82'):cached_ready=False
                return cached_ready
            remaining=budget-max(time.monotonic()-start,time.time()-wall_start)
            if remaining<=0:break
            outcome=run(command,workspace,env,case/'events.jsonl',case/'stderr.log',Limits(seconds=min(60,remaining)),ready,lambda:artifact_version(workspace))
            dropped=complete_events(case/'events.jsonl',case/'complete-events.jsonl')
            calls,usage,parsed=b.events(a.host,case/'complete-events.jsonl');science=grade(task,workspace)
            unaided=not uses_plugin(calls) if arm=='native' else True
            result={'task':task['id'],'arm':arm,'accepted':bool(science['passed'] and outcome['evidence_ready'] and unaided),
                'agent_finished':bool(parsed['completed'] and outcome['exit_code']==0),'scientific_checks':science,
                'native_unaided':unaided,'incomplete_event_lines':dropped,**outcome}
            results.append(result);b.write(case/'result.json',result)
            summary('running')
            print(json.dumps({'task':task['id'],'arm':arm,'accepted':result['accepted'],'stop_reason':outcome['stop_reason'],'seconds':round(outcome['duration_s'],1)}),flush=True)
            if outcome['stop_reason']=='clock_gap':
                summary('clock_gap');raise SystemExit('Machine suspension invalidated this check')
    summary('complete' if len(results)==len(tasks)*len(arms) else 'budget_exhausted')
    print(f'Development check: {sum(c["accepted"] for c in results)}/{len(results)} accepted, {time.monotonic()-start:.1f}s; budget {budget}s.')
    raise SystemExit(0 if len(results)==len(tasks)*len(arms) and all(c['accepted'] for c in results) else 1)


if __name__=='__main__':main()
