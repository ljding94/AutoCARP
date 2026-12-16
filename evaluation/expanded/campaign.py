"""Detached CA-16 preparation -> separate pilot -> frozen 108-attempt campaign."""
import argparse
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time

from evaluation.remote.campaign import runtime_identity
from evaluation.expanded.run import run,endpoint_for,Availability,sha,write
from evaluation.expanded.design import designs
from evaluation.expanded.catalog import build


def pilot_gate(root,results):
    """Validate instrumentation, never select tasks from favorable pass rates."""
    expected=len(designs(True))*2
    checks={'all_attempts_recorded':len(results)==expected,
        'both_arms_per_family':all({c['arm'] for c in results if c['family']==family}=={'native','autocarp'} for family in {d['family'] for d in designs(True)}),
        'isolation_probes_passed':all(c['checks'].get('project_isolation_selftest') is True for c in results),
        'timing_valid':all(c['checks'].get('valid_timing') is True for c in results),
        'input_integrity':json.loads((Path(root)/'input-integrity.json').read_text())['passed']}
    return {'passed':all(checks.values()),'checks':checks,'agent_pass_count_not_a_gate':True,
            'note':'Scientific/deliverable failures remain failures. The main task set and grader are fixed before pilot; no outcome-based task selection or automatic retries.'}


class Monitor:
    def __init__(self,root):
        self.root=Path(root);self.public=self.root/'public';self.public.mkdir();self.phase='starting';self.completed=0;self.planned=0;self.state='running';self.active=None;self.started=time.monotonic();self.lock=threading.Lock();self.stop=False
        (self.public/'index.html').write_text('''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>CA-16 Spark campaign</title><style>body{font:18px/1.6 system-ui;max-width:900px;margin:3rem auto;padding:1rem;background:#f5f7f1;color:#173c35}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:white;padding:1rem;border-radius:12px}a{color:#146f69}</style><h1>Expanded AutoCARP evaluation</h1><p>18 tasks × native/AutoCARP × 3 repetitions = 108 primary attempts. Six separate pilot pairs and nine separate error/scope controls are excluded from primary rates.</p><p>Pi + local Ergo on Spark. Preparation, independent references, bounded attempts, plots and reports run without a laptop or SSH tunnel. No automatic retries. The remote worker has a 33-hour outer deadline, including a six-hour total pause budget for model outages between attempts.</p><pre id="status">Loading saved progress…</pre><p><a href="progress.json">Saved progress</a> · <a href="pilot/index.html">Unscored pilot, when complete</a> · <a href="comparison/index.html">Primary comparison, when complete</a> · <a href="comparison/report.pdf">Preliminary comparison PDF, when complete</a> · <a href="controls-summary.json">Separate controls, when complete</a></p><p>Final interpretation and PDF/figure review remain pending after automatic completion. Counts while running do not establish comparative efficacy.</p><script>async function refresh(){try{const x=await fetch('progress.json',{cache:'no-store'});document.getElementById('status').textContent=JSON.stringify(await x.json(),null,2)}catch(e){document.getElementById('status').textContent='Cannot refresh; inspect saved progress.json.'}}refresh();setInterval(refresh,15000)</script></html>''')
        self.save();self.thread=threading.Thread(target=self.loop,daemon=True);self.thread.start()
    def save(self):
        data={'state':self.state,'phase':self.phase,'completed_in_phase':self.completed,'planned_in_phase':self.planned,'primary_planned':108,'updated_utc':datetime.now(timezone.utc).isoformat(),'elapsed_s':round(time.monotonic()-self.started,1),'active':self.active,'primary_report_ready':(self.public/'comparison/index.html').is_file(),'human_review':'pending'}
        availability=self.root/'availability.json'
        if availability.exists():
            a=json.loads(availability.read_text());data.update(model_paused=a['paused'],model_pause_spent_s=a['spent_s'])
        refs=self.root/('pilot-references' if self.phase.startswith('pilot') else 'main-references')/'progress.json'
        if self.phase.endswith('references') and refs.exists():data['reference_progress']=json.loads(refs.read_text())
        write(self.public/'progress.json',data)
    def loop(self):
        while not self.stop:
            with self.lock:self.save()
            time.sleep(10)
    def update(self,phase,completed=0,planned=0,task=None,arm=None):
        with self.lock:
            self.phase=phase;self.completed=completed;self.planned=planned;self.active={'task':task,'arm':arm} if task else None;self.save()
    def finish(self,state,error=None):
        self.stop=True
        with self.lock:
            self.state=state;self.active={'error':error} if error else None;self.save()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('root','spec','mesh'):p.add_argument('--'+n,required=True)
    args=p.parse_args();root=Path(args.root).resolve();root.mkdir(parents=True,exist_ok=False)
    monitor=Monitor(root);spec=json.loads(Path(args.spec).read_text());env=os.environ|spec['mcp_server']['env'];os.environ.update(spec['mcp_server']['env'])
    env['PATH']=os.pathsep.join(spec['host_bin_dirs'])+':'+os.environ.get('PATH','/usr/bin:/bin');os.environ['PATH']=env['PATH']
    source=Path(__file__).resolve().parents[2];python=spec['mcp_server']['env']['AUTOCARP_CARPUTILS_PYTHON']
    try:
        if subprocess.check_output(['git','status','--porcelain'],cwd=source,text=True).strip():raise ValueError('Use a clean committed evaluator checkout')
        identity=runtime_identity(spec,source);availability=Availability(endpoint_for(spec),root/'availability.json');availability.wait()
        write(root/'campaign-plan.json',{'evaluator_commit':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),'candidate_commit':spec['source_commit'],'wheel_sha256':sha(spec['wheel']),'identity':identity,'model':'ergo-local/ergo','pilot_design':designs(True),'primary_design':designs(False),'primary_attempts':108,'pilot_attempts':12,'controls':9,'automatic_retries':False,'manual_assistance':False,'protocol_changes_after_pilot':False,'pilot_gate':'instrumentation and integrity only, never a favorable agent pass rate','outer_deadline_seconds':118800,'model_availability_pause_budget_seconds':21600})
        monitor.update('environment-checks')
        # The full required suite is run with simulator/MCP enabled before any agent.
        checkenv=env|{'AUTOCARP_INTEGRATION':'1','AUTOCARP_MCP_INTEGRATION':'1','AUTOCARP_MCP_COMMAND':spec['mcp_server']['command']+' -m autocarp.mcp_server','AUTOCARP_MCP_CWD':str(source),'AUTOCARP_CLI_CWD':str(source),'AUTOCARP_CA05_EVIDENCE_DIR':str(root/'integration-evidence')}
        # Source-checkout tests include the project-only control center. The wheel
        # has already been checked byte-for-byte against this exact source commit.
        checkenv['PYTHONPATH']=str(source/'src')
        checkenv['PATH']=str(Path(spec['mcp_server']['command']).parent)+':'+checkenv['PATH']
        with (root/'required-tests.log').open('wb') as log:
            result=subprocess.run([spec['mcp_server']['command'],'-m','unittest','discover','-s','tests','-v'],cwd=source,env=checkenv,stdout=log,stderr=subprocess.STDOUT,timeout=600)
        if result.returncode:raise RuntimeError('Required Spark tests failed; private log retained; no agent cohort started')
        write(root/'environment-checks.json',{'tests_exit_code':result.returncode,'runtime_identity':identity,'scientific_python_reportlab':subprocess.check_output([python,'-c','import reportlab;print(reportlab.Version)'],env=env,text=True).strip(),'laptop_proxy_required':False})
        from evaluation.expanded.prepare import create
        from evaluation.expanded.visuals import prepare as visuals,movies
        from evaluation.expanded.publish import publish
        examples=Path(spec['mcp_server']['env']['AUTOCARP_OPENCARP_ROOT'])/'share/examples'
        monitor.update('pilot-references');create(root/'pilot-references',args.mesh,pilot=True)
        pt=build(root/'pilot-references',args.mesh,examples,pilot=True)
        results=run(root/'pilot',spec,pt,availability,trials=1,pilot=True,progress=lambda state,c,n,t,a:monitor.update('pilot-attempts',c,n,t,a))
        gate=pilot_gate(root/'pilot',results);write(root/'pilot-gate.json',gate)
        if not gate['passed']:raise RuntimeError('Pilot instrumentation/integrity gate blocked main cohort')
        monitor.update('pilot-publication');manifest=visuals(root/'pilot',args.mesh);movies(root/'pilot/visualizations',manifest);publish(root/'pilot',root/'public/pilot',pilot=True)
        monitor.update('main-references');create(root/'main-references',args.mesh,pilot=False)
        tasks=build(root/'main-references',args.mesh,examples,pilot=False)
        if {d['id'] for d in pt}&{d['id'] for d in tasks}:raise RuntimeError('Pilot/task IDs overlap')
        results=run(root/'primary',spec,tasks,availability,trials=3,progress=lambda state,c,n,t,a:monitor.update('primary-attempts',c,n,t,a))
        monitor.update('primary-visualization',108,108);manifest=visuals(root/'primary',args.mesh);movies(root/'primary/visualizations',manifest)
        monitor.update('primary-publication',108,108);publication=publish(root/'primary',root/'public/comparison');write(root/'publication.json',publication)
        controls=[]
        for trial in (1,2,3):
            availability.wait();monitor.update('separate-controls',(trial-1)*3,9)
            out=root/f'controls-{trial}'
            with (root/f'controls-{trial}.private.log').open('wb') as log:
                done=subprocess.run([python,'-m','evaluation.ca09.controls','--spec',args.spec,'--output',str(out),'--hosts','pi','--timeout','120'],cwd=source,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=450)
            if done.returncode:raise RuntimeError('Separate controls interrupted; primary cohort remains complete and preserved')
            controls.extend({**c,'control_repetition':trial} for c in json.loads((out/'summary.json').read_text())['cases'])
        write(root/'public/controls-summary.json',{'scope':'AutoCARP-only controls; excluded from 108 primary attempts','cases':controls})
        write(root/'completion.json',{'state':'complete_awaiting_human_review','primary_attempts':len(results),'separate_control_attempts':len(controls),'publication':publication,'raw_archive':str(root),'laptop_dependency':False})
        monitor.update('complete',108,108);monitor.finish('complete_awaiting_human_review')
        print(json.dumps({'state':'complete_awaiting_human_review','root':str(root),'primary':108,'controls':len(controls)}),flush=True)
    except Exception as error:
        monitor.finish('blocked',type(error).__name__+': '+str(error)[:900]);write(root/'failure.json',{'phase':monitor.phase,'error':type(error).__name__+': '+str(error)[:900],'evidence_preserved':True,'automatic_retries':False});raise


if __name__=='__main__':main()
