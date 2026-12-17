"""Detached, sequential CA-18 campaign; all failures retained, no retries."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from evaluation.remote.campaign import runtime_identity
from evaluation.expanded.run import Availability,endpoint_for,sha,write
from evaluation.reliability.run import run
from evaluation.reliability.design import designs
from evaluation.reliability.prepare import create
from evaluation.reliability.catalog import build


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('root','spec','mesh','gate'):parser.add_argument('--'+name,required=True)
    args=parser.parse_args();root=Path(args.root).resolve();root.mkdir(parents=True,exist_ok=False)
    source=Path(__file__).resolve().parents[2];spec=json.loads(Path(args.spec).read_text());identity=runtime_identity(spec,source)
    os.environ.update(spec['mcp_server']['env']);os.environ['PATH']=os.pathsep.join(spec['host_bin_dirs'])+':'+os.environ.get('PATH','/usr/bin:/bin')
    phase='preflight'
    def status(state='running',**extra):write(root/'status.json',{'state':state,'phase':phase,**extra})
    try:
        if subprocess.check_output(['git','status','--porcelain'],cwd=source,text=True).strip():raise ValueError('Clean committed evaluator required')
        gate=json.loads(Path(args.gate).read_text())
        if gate.get('passed') is not True or gate.get('candidate_commit')!=spec['source_commit'] or gate.get('wheel_sha256')!=sha(spec['wheel']):raise ValueError('Independent real-demo gate does not bind this candidate')
        if gate.get('evaluator_files')!={str(p.relative_to(source)):sha(p) for p in (source/'evaluation/reliability').glob('*.py')}:raise ValueError('Real-demo gate evaluator hash mismatch')
        write(root/'development-gate.json',gate)
        write(root/'campaign-plan.json',{'evaluator_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip(),
            'candidate_commit':spec['source_commit'],'wheel_sha256':sha(spec['wheel']),'identity':identity,
            'primary_design':designs(),'pilot_design':designs(True),'primary_attempts':108,'pilot_attempts':12,
            'model':'ergo-local/ergo','target_autocarp_passes':44,'target_denominator':54,
            'target_status':'not_observed','automatic_retries':False,'manual_assistance':False,
            'pilot_gate':'Instrumentation, isolation, timing and integrity only; no outcome-based task selection.',
            'frozen_previous_results':'CA-16 and CA-17 unchanged; not pooled with this new cohort.',
            'outer_deadline_s':118800,'model_outage_pause_budget_s':21600})
        status()
        env=os.environ|{'PYTHONPATH':str(source/'src'),'AUTOCARP_INTEGRATION':'1','AUTOCARP_MCP_INTEGRATION':'1',
            'AUTOCARP_MCP_COMMAND':spec['mcp_server']['command']+' -m autocarp.mcp_server',
            'AUTOCARP_MCP_CWD':str(source),'AUTOCARP_CLI_CWD':str(source),'AUTOCARP_CA05_EVIDENCE_DIR':str(root/'integration-evidence')}
        env['PATH']=str(Path(spec['mcp_server']['command']).parent)+':'+env['PATH']
        with (root/'required-tests.log').open('wb') as log:
            tests=subprocess.run([spec['mcp_server']['command'],'-m','unittest','discover','-s','tests','-v'],cwd=source,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=600)
        if tests.returncode:raise RuntimeError('Required Spark suite failed before any agent attempt')
        write(root/'environment-checks.json',{'required_tests_exit_code':0,'runtime_identity':identity,'common_snapshot_compatibility_gate':os.environ.get('OPENCARP_PARAM_COMPARE'),'no_laptop_dependency':True})
        availability=Availability(endpoint_for(spec),root/'availability.json');availability.wait()
        examples=Path(spec['mcp_server']['env']['AUTOCARP_OPENCARP_ROOT'])/'share/examples'
        # Both designs and grader are committed before pilot. Reference generation
        # does not inspect agent outcomes and cannot change the task set.
        phase='primary-references';status();create(root/'main-references',args.mesh)
        phase='pilot-references';status();create(root/'pilot-references',args.mesh,True)
        phase='pilot';status()
        pilot=run(root/'pilot',spec,build(root/'pilot-references',args.mesh,examples,True),availability,trials=1,pilot=True,
                  progress=lambda state,c,n,t,a:status(completed=c,planned=n,task=t,arm=a))
        checks={'all_12_recorded':len(pilot)==12,'both_arms_per_family':all({c['arm'] for c in pilot if c['family']==f}=={'native','autocarp'} for f in {d['family'] for d in designs(True)}),
                'timing':all(c['checks']['valid_timing'] for c in pilot),'isolation':all(c['checks']['project_isolation_selftest'] for c in pilot),
                'integrity':json.loads((root/'pilot/input-integrity.json').read_text())['passed']}
        write(root/'pilot-gate.json',{'passed':all(checks.values()),'checks':checks,'agent_pass_count_not_a_gate':True})
        if not all(checks.values()):raise RuntimeError('Pilot instrumentation gate failed; no primary attempts')
        phase='primary';status()
        primary=run(root/'primary',spec,build(root/'main-references',args.mesh,examples),availability,trials=3,
                    progress=lambda state,c,n,t,a:status(completed=c,planned=n,task=t,arm=a))
        if len(primary)!=108:raise RuntimeError('Incomplete primary cohort')
        if runtime_identity(spec)!=identity:raise RuntimeError('Candidate runtime changed')
        # Numerical/agent acceptance is provisional until reports and saved-source
        # visualizations receive separate scientific and visual review.
        phase='complete';status('complete_awaiting_human_review',completed=108,planned=108,
            autocarp_passes=sum(c['passed'] for c in primary if c['arm']=='autocarp'),
            native_passes=sum(c['passed'] for c in primary if c['arm']=='native'))
    except Exception as error:
        status('infrastructure_blocked',error=type(error).__name__+': '+str(error)[:700],attempts_preserved=True,automatic_retries=False)
        raise


if __name__=='__main__':main()
