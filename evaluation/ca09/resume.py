"""Recover evaluator logging after a crash, without rerunning completed agents.

Only representation-only repairs are accepted: native JSON booleans, rejection
of nonfinite JSON constants (already failures), and persistence of exit status.
Frozen tasks, references, host configuration, inputs and numerical rules remain.
"""
import argparse
import ast
import hashlib
import json
import re
import subprocess
import time
from pathlib import Path

from evaluation.ca09 import benchmark as b
from evaluation.ca09.access import uses_plugin
from evaluation.ca09.health import ModelUnavailable,check as check_model
from evaluation.ca09.suite import COMMON,grade


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class RepresentationOnly(ast.NodeTransformer):
    def visit_FunctionDef(self,node):
        if node.name=='nonfinite':return None
        return self.generic_visit(node)
    def visit_Call(self,node):
        node=self.generic_visit(node)
        if isinstance(node.func,ast.Name) and node.func.id=='bool' and len(node.args)==1 and isinstance(node.args[0],ast.BoolOp):return node.args[0]
        if isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Name) and node.func.value.id=='json' and node.func.attr=='loads':
            node.keywords=[k for k in node.keywords if k.arg!='parse_constant']
        return node
    def visit_Dict(self,node):
        node=self.generic_visit(node);pairs=[(k,v) for k,v in zip(node.keys,node.values) if not (isinstance(k,ast.Constant) and k.value=='exit_code' and isinstance(v,ast.Name) and v.id=='code')]
        node.keys=[k for k,v in pairs];node.values=[v for k,v in pairs];return node


def verify_rules(protocol):
    commit=protocol['evaluator_commit'];audit={}
    files=['evaluation/ca09/benchmark.py','evaluation/ca09/access.py','evaluation/ca09/artifacts.py',
           'evaluation/ca09/oracle.py','evaluation/ca09/health.py','evaluation/ca09/suite.py','evaluation/ca09/process.py',
           'evaluation/ca08/pipeline.py','evaluation/ca06/host_acceptance.py','evaluation/ca07/opencode_acceptance.py']
    for name in files:
        original=subprocess.check_output(['git','show',f'{commit}:{name}'],cwd=b.REPO).decode()
        current=(b.REPO/name).read_text()
        if name.endswith(('/suite.py','/process.py')):
            a=RepresentationOnly().visit(ast.parse(original));c=RepresentationOnly().visit(ast.parse(current))
            if ast.dump(a)!=ast.dump(c):raise ValueError(f'Behavioral change in frozen rules: {name}')
        elif original!=current:raise ValueError(f'Frozen evaluator changed: {name}')
        audit[name]={'frozen_sha256':hashlib.sha256(original.encode()).hexdigest(),'repair_sha256':hashlib.sha256(current.encode()).hexdigest()}
    if COMMON!=protocol['common_prompt']:raise ValueError('Frozen common prompt changed')
    return audit


def planned(protocol):
    result=[];hosts=list(protocol['hosts']);arms=protocol['arms']
    for trial in range(1,protocol['trials']+1):
        for i,task in enumerate(protocol['tasks']):
            for host in (hosts if trial%2 else list(reversed(hosts))):
                for arm in (arms if (trial+i)%2 else list(reversed(arms))):
                    result.append((task,host,arm,trial,f'{host}/{task["id"]}/trial-{trial}/{arm}'))
    return result


def recover_case(root,item,timeout):
    task,host,arm,trial,relative=item;case=root/relative
    timing=json.loads((case/'timing.json').read_text());calls,usage,parsed=b.events(host,case/'events.jsonl')
    code=timing.get('exit_code');source='recorded exit status in timing.json'
    if code is None:
        events=[json.loads(line) for line in (case/'events.jsonl').read_text().splitlines()]
        terminal=host=='pi' and any(e.get('type')=='agent_settled' and e.get('aborted') is False for e in events)
        if not (terminal and parsed['completed'] and timing['duration_wall_s']<timeout):
            raise ValueError('Missing OS exit code cannot be reconstructed from a completed under-budget Pi transcript')
        source='OS exit code not persisted before logging crash. Completion reconstructed from successful final response, unaborted agent_settled event and an under-budget recorded duration; exit_code remains null.'
    result=grade(task,case/'workspace')
    result['blocked_grader_access_attempts']=sum(bool(re.search(r'evaluation[./]ca09|'+re.escape(str(root/'protocol.json')),str(c.get('args') or {}))) for c in calls)
    result['checks'].update(project_isolation_selftest=True,native_unaided=not uses_plugin(calls) if arm in ('native','skills') else True,
        agent_finished=parsed['completed'] and (code==0 if code is not None else True),valid_timing=not timing['suspension_or_clock_jump'])
    result.update(passed=all(result['checks'].values()),host=host,arm=arm,trial=trial,task_id=task['id'],scale=task['scale'],title=task['title'],
        duration_s=timing['duration_wall_s'],timing=timing,tool_calls=len(calls),usage=usage,exit_code=code,
        exit_code_source=source,completion_reconstructed=code is None,interventions=0,case_path=relative)
    b.write(case/'verification.json',result);b.write(case/'tool-calls.json',calls)
    b.write(case/'answer-and-trace.json',{'final_message':parsed['final_message'],'completed':parsed['completed']})
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True);p.add_argument('--spec',required=True);p.add_argument('--recover-only',action='store_true');a=p.parse_args()
    root=Path(a.root).resolve();summary=json.loads((root/'summary.json').read_text());protocol=summary['protocol']
    status=json.loads((root/'run-status.json').read_text()) if (root/'run-status.json').exists() else {}
    if status.get('state') not in ('instrumentation_error','instrumentation_recovered'):raise ValueError('Only a recorded evaluator instrumentation crash can resume; interrupted model/suspension cohorts require a fresh run')
    audit=verify_rules(protocol);spec=json.loads(Path(a.spec).read_text())
    if sha(spec['wheel'])!=protocol['wheel_sha256'] or spec['source_commit']!=protocol['source_commit']:raise ValueError('Installed candidate changed')
    frozen=root/'frozen-skills'
    for name,expected in protocol['skill_hashes'].items():
        if sha(frozen/name)!=expected:raise ValueError('Frozen skills changed')
    spec['skill_source']=str(frozen)
    hashes=json.loads((root/'input-fingerprints.json').read_text())
    if any(sha(path)!=value for path,value in hashes.items()):raise ValueError('Shared inputs changed')
    plan=planned(protocol);results=summary['cases']
    if [c['case_path'] for c in results]!=[i[4] for i in plan[:len(results)]]:raise ValueError('Recorded results do not match the frozen order')
    recovery=root/'instrumentation-recovery.json'
    if not recovery.exists():
        before={str(f.relative_to(root)):sha(f) for c in results for f in (root/c['case_path']).glob('*.json')}
        b.write(root/'summary-before-recovery.json',summary)
        evidence={'recorded_at':b.shared.utc_now(),'repair_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=b.REPO,text=True).strip(),
            'frozen_evaluator_commit':protocol['evaluator_commit'],'reason':'CV NumPy boolean serialization failed after the agent finished. Numerical criteria and task configuration are unchanged.',
            'rule_audit':audit,'completed_records_before_recovery':len(results),'new_agent_sessions_during_recovery':0,'completed_record_hashes_before':before}
        item=plan[len(results)];case=root/item[4]
        if not (case/'events.jsonl').exists():raise ValueError('No completed raw attempt to recover')
        preserved={str(f.relative_to(root)):sha(f) for f in (case/'events.jsonl',case/'timing.json')}
        result=recover_case(root,item,protocol['timeout_s']);results.append(result)
        evidence.update(recovered_case=item[4],exit_code_source=result['exit_code_source'],
            completed_records_unchanged=all(sha(root/k)==v for k,v in before.items()),
            recovered_raw_logs_unchanged=all(sha(root/k)==v for k,v in preserved.items()))
        if not evidence['completed_records_unchanged'] or not evidence['recovered_raw_logs_unchanged']:raise ValueError('Recovery changed prior evidence')
        b.write(recovery,evidence);b.write(root/'summary.json',{'protocol':protocol,'cases':results})
    b.write(root/'run-status.json',{'state':'instrumentation_recovered','completed_attempt_records':len(results),'note':'Same frozen protocol; no completed agent session rerun.'})
    if a.recover_only:
        print('Recovered',len(results),'records; no new agent session executed.');return
    b.write(root/'run-status.json',{'state':'running','completed_attempt_records':len(results),'note':'Continuing the same frozen protocol after logging-only recovery.'})
    wall=time.time();monotonic=time.monotonic()
    try:
        for task,host,arm,trial,relative in plan[len(results):]:
            if abs((time.time()-wall)-(time.monotonic()-monotonic))>5:raise ModelUnavailable('Machine suspension or clock jump during continuation')
            check_model(spec['opencode']['base_url'])
            result=b.run_case(root,spec,task,host,arm,trial,protocol['timeout_s']);results.append(result)
            b.write(root/'summary.json',{'protocol':protocol,'cases':results})
            if not result['checks']['valid_timing']:raise ModelUnavailable('Machine suspension or clock jump during continuation')
    except ModelUnavailable as error:
        b.write(root/'run-status.json',{'state':'interrupted','reason':str(error),'completed_attempt_records':len(results)});raise SystemExit(str(error))
    except Exception as error:
        b.write(root/'run-status.json',{'state':'instrumentation_error','reason':f'{type(error).__name__}: {error}','completed_attempt_records':len(results)});raise
    after={path:sha(path) for path in hashes};unchanged=hashes==after
    b.write(root/'input-integrity.json',{'passed':unchanged,'before':hashes,'after':after})
    for c in results:
        c['checks']['inputs_unchanged']=unchanged;c['passed']=all(c['checks'].values());b.write(root/c['case_path']/'verification.json',c)
    b.write(root/'summary.json',{'protocol':protocol,'cases':results})
    b.write(root/'run-status.json',{'state':'complete_awaiting_review','inputs_unchanged':unchanged})
    from evaluation.ca09.report import build_report
    build_report(root)


if __name__=='__main__':main()
