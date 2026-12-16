"""A bounded agent report revision that preserves the original study and report."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

from evaluation.ca09.benchmark import command_for, events, write
from evaluation.ca09.bounded import Limits, artifact_version, run
from evaluation.studies.verify import hashes


def revise(spec_file, source_workspace, output, brief):
    source=Path(source_workspace).resolve();root=Path(output).resolve()
    if root.exists():raise ValueError('Report revisions require a fresh evidence root')
    spec=json.loads(Path(spec_file).read_text());before=hashes(source)
    original=json.loads((source/'report-spec.json').read_text())
    task={'id':'report-review','title':'Review a saved study report','scale':'tissue','inputs':{'prior-workspace':str(source)},'expected':{},'prompt':Path(brief).read_text()}
    case=root/'pi/report-review/trial-1/autocarp';case.mkdir(parents=True)
    ws,command,env=command_for(spec,case,task,'pi','autocarp')
    # Copy only previously declared, core-validated public report artifacts. Raw
    # simulations stay in the read-only input workspace, without a new execution.
    for artifact in original['artifacts']:
        path=(source/artifact['path']).resolve()
        if not path.is_relative_to(source):raise ValueError('Prior artifact escapes source workspace')
        target=ws/artifact['path'];target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,target)
    write(ws/'prior-report-spec.json',original)
    write(root/'protocol.json',{'scope':'development_report_revision','source_workspace':str(source),'original_report_sha256':hashlib.sha256((source/'report/report.pdf').read_bytes()).hexdigest(),'candidate':spec.get('candidate',{}),'task':task['prompt'],'limits':{'seconds':240,'tools':30},'simulation_reruns':False})
    result=run(command,ws,env,case/'events.jsonl',case/'stderr.log',Limits(seconds=240,tools=30,repeated_calls=4),ready=lambda:False,progress=lambda:artifact_version(ws))
    calls,usage,parsed=events('pi',case/'events.jsonl')
    checks={'agent_finished':result['exit_code']==0 and parsed['completed'],'original_workspace_preserved':before==hashes(source),'report_present':(ws/'report/report.pdf').is_file()}
    verdict={'passed':all(checks.values()),'checks':checks,'case_path':str(case.relative_to(root)),'source_workspace':str(source),'duration_s':result['duration_s'],'tool_calls':len(calls),'termination':result,'scope':'development_report_revision; no new simulations or efficacy measurements'}
    write(case/'verification.json',verdict);write(case/'answer-and-trace.json',parsed);write(case/'tool-calls.json',calls);write(root/'summary.json',verdict)
    print(json.dumps(verdict),flush=True)
    return verdict['passed']


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('spec','source-workspace','output','brief'):p.add_argument('--'+name,required=True)
    a=p.parse_args();raise SystemExit(0 if revise(a.spec,a.source_workspace,a.output,a.brief) else 1)
