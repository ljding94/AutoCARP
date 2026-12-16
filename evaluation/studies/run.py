"""Bounded Pi/local-Ergo demonstrations with independent post-run checks.

This is development acceptance, not a scored native-agent comparison. Every
attempt has a fresh directory and retained status, including failures/timeouts.
"""
import argparse
from dataclasses import asdict
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
from urllib.parse import urlsplit

from evaluation.ca09.benchmark import command_for, events, write
from evaluation.ca09.bounded import Limits, artifact_version, run as bounded_run
from evaluation.ca09.health import check as model_health
from evaluation.ca09.access import uses_plugin
from evaluation.studies.protocol import tasks
from evaluation.studies.verify import verify


def run(spec_path, output, mesh, references, selected, seconds=480, tools=100, organ_duration_ms=30):
    spec=json.loads(Path(spec_path).read_text());root=Path(output).resolve()
    if root.exists():raise ValueError('Use a fresh demonstration output directory; failed attempts are preserved')
    models=json.loads(Path(spec['pi']['models']).read_text());endpoint=models['providers']['ergo-local']['baseUrl']
    hostname=urlsplit(endpoint).hostname
    if hostname!='localhost' and not ipaddress.ip_address(hostname).is_private:
        raise ValueError('Only configured local Ergo is authorized; no cloud fallback')
    root.mkdir(parents=True)
    frozen=root/'skills';shutil.copytree(Path(spec['skill_source'])/'skills',frozen/'skills');spec['skill_source']=str(frozen)
    requested=[t for t in tasks(mesh, organ_duration_ms) if t['id'] in selected]
    if not requested or len(requested)!=len(selected):raise ValueError('Choose unique cell,tissue,organ study IDs')
    limits=Limits(seconds=seconds,tools=tools,repeated_calls=5,stable_seconds=.5)
    runtime=Path(spec['mcp_server']['command']).parent.parent
    identity={str(p.relative_to(runtime)):hashlib.sha256(p.read_bytes()).hexdigest() for p in runtime.rglob('autocarp/*.py') if p.is_file()}
    if not identity:raise ValueError('Installed candidate Python files were not found for integrity recording')
    input_hashes={source:hashlib.sha256(Path(source).read_bytes()).hexdigest() for t in requested for source in t['inputs'].values()}
    write(root/'protocol.json',{'scope':'development_nonbenchmark','source_commit':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),'source_diff_sha256':hashlib.sha256(subprocess.check_output(['git','diff','HEAD'])).hexdigest(),'model':'ergo-local/ergo','host':'pi','limits':asdict(limits),'task_briefs':requested,'reference_sha256':hashlib.sha256(Path(references).read_bytes()).hexdigest(),'input_hashes':input_hashes,'runtime_python_hashes':identity,'candidate':spec.get('candidate',{}),'retries':'No automatic retries. Any later correction uses a new evidence root and is reported separately.','authorship':'Agent writes all scientific narrative and report specification; AutoCARP renders portable reports. Independent checks are separate.'})
    expected=json.loads(Path(references).read_text());results=[];started=time.monotonic()
    write(root/'progress.json',{'state':'running','completed':0,'planned':len(requested)})
    for task in requested:
        model_health(endpoint)
        case=root/'pi'/task['id']/'trial-1/autocarp';case.mkdir(parents=True)
        workspace,command,env=command_for(spec,case,task,'pi','autocarp')
        write(case/'launch.json',{'command':command,'cwd':str(workspace),'limits':asdict(limits),'model':'ergo-local/ergo'})
        # No evidence early-stop: the agent must finish its scientific narrative.
        termination=bounded_run(command,workspace,env,case/'events.jsonl',case/'stderr.log',limits,ready=lambda:False,progress=lambda:artifact_version(workspace))
        calls,usage,parsed=events('pi',case/'events.jsonl')
        verdict=verify(task,workspace,expected)
        verdict['checks']['agent_finished']=termination['exit_code']==0 and parsed['completed']
        verdict['checks']['used_autocarp']=uses_plugin(calls)
        verdict['checks']['plan_before_execution']=(workspace/'plan.json').is_file() and bool(list((workspace/'original').glob('*/study.json'))) and (workspace/'plan.json').stat().st_mtime_ns<=min(p.stat().st_mtime_ns for p in (workspace/'original').glob('*/study.json'))
        verdict['passed']=all(verdict['checks'].values())
        verdict.update(duration_s=termination['duration_s'],tool_calls=len(calls),usage=usage,case_path=str(case.relative_to(root)),termination=termination)
        write(case/'verification.json',verdict);write(case/'tool-calls.json',calls);write(case/'answer-and-trace.json',parsed)
        results.append(verdict)
        write(root/'summary.json',{'scope':'development_nonbenchmark','cases':results})
        write(root/'progress.json',{'state':'running','completed':len(results),'planned':len(requested),'last_study':task['id'],'elapsed_s':time.monotonic()-started})
        print(json.dumps({'study_id':task['id'],'passed':verdict['passed'],'seconds':verdict['duration_s'],'tools':len(calls),'failed_checks':[k for k,v in verdict['checks'].items() if not v]}),flush=True)
    integrity=all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in input_hashes.items())
    runtime_intact=all((runtime/p).is_file() and hashlib.sha256((runtime/p).read_bytes()).hexdigest()==h for p,h in identity.items())
    integrity=integrity and runtime_intact
    write(root/'input-integrity.json',{'passed':integrity,'runtime_unchanged':runtime_intact,'sources':input_hashes})
    write(root/'progress.json',{'state':'complete_awaiting_review','completed':len(results),'planned':len(requested),'elapsed_s':time.monotonic()-started,'input_integrity':integrity})
    return all(r['passed'] for r in results) and integrity


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('spec','output','mesh','references'):p.add_argument('--'+name,required=True)
    p.add_argument('--studies',default='cell,tissue,organ');p.add_argument('--seconds',type=float,default=480);p.add_argument('--tools',type=int,default=100)
    p.add_argument('--organ-duration-ms',type=int,default=30)
    a=p.parse_args();raise SystemExit(0 if run(a.spec,a.output,a.mesh,a.references,a.studies.split(','),a.seconds,a.tools,a.organ_duration_ms) else 1)
