"""Unattended 78-attempt Spark cohort, separate controls and automatic reports."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from html import escape
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import zipfile
from evaluation.ca09.process import run_process
from evaluation.remote.job import write

PLANNED = 78


def load(path, default=None):
    try:return json.loads(Path(path).read_text())
    except (OSError, ValueError):return default


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def runtime_identity(spec,repo=None):
    """Verify the installed implementation against the exact recorded wheel."""
    prefix=Path(spec['mcp_server']['command']).parent.parent
    packages=list(prefix.glob('lib/python*/site-packages/autocarp'))
    if len(packages)!=1:raise ValueError('Cannot identify installed AutoCARP package')
    hashes={}
    with zipfile.ZipFile(spec['wheel']) as archive:
        for name in archive.namelist():
            if not name.startswith('autocarp/') or not name.endswith(('.py','.json')):continue
            installed=packages[0]/name.removeprefix('autocarp/')
            if installed.read_bytes()!=archive.read(name):raise ValueError('Installed implementation differs from wheel: '+name)
            if repo is not None:
                committed=subprocess.check_output(['git','show',spec['source_commit']+':src/'+name],cwd=repo)
                if committed!=archive.read(name):raise ValueError('Wheel differs from recorded runtime commit: '+name)
            hashes[name]=sha(installed)
    if not hashes:raise ValueError('Empty runtime wheel')
    return {'wheel_sha256':sha(spec['wheel']),'installed_files':hashes}


class Campaign:
    def __init__(self,root):
        self.root=Path(root);self.started=time.monotonic();self.phase='starting';self.completed=0

    def refresh(self,state='running',error=None):
        summary=load(self.root/'primary/summary.json',{})
        self.completed=max(self.completed,len(summary.get('cases',[])))
        status={'state':state,'phase':self.phase,'completed':self.completed,
            'planned':PLANNED,'elapsed_s':round(time.monotonic()-self.started,1),
            'updated_utc':datetime.now(timezone.utc).isoformat(),
            'report_ready':(self.root/'primary/report.pdf').is_file(),
            'note':'Completion counts only while running. Final comparisons require scientific and visual review.'}
        if error:status['error']=str(error)
        write(self.root/'progress.json',status)
        return status

    def step(self,name,command,env,timeout,required=True):
        self.phase=name;folder=self.root/'phases'/name;folder.mkdir(parents=True)
        print(json.dumps({'phase':name,'state':'starting'}),flush=True)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(run_process,command,Path.cwd(),env,folder/'stdout.log',folder/'stderr.log',timeout)
            while not future.done():
                self.refresh();time.sleep(1)
            code,seconds=future.result()
        write(folder/'result.json',{'exit_code':code,'seconds':seconds,'command':list(map(str,command))})
        print(json.dumps({'phase':name,'exit_code':code,'seconds':round(seconds,1)}),flush=True)
        if code and required:raise RuntimeError(f'{name} exited {code}; inspect phases/{name}/stderr.log. No attempts are retried.')
        return code


def progress_page(root):
    (root/'index.html').write_text('''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AutoCARP Spark campaign</title><style>body{font:18px/1.6 system-ui;max-width:900px;margin:3rem auto;padding:1rem;background:#f4f6ef;color:#17362f}pre{white-space:pre-wrap;overflow-wrap:anywhere}a{color:#146586}</style><h1>AutoCARP on Spark</h1><p>13 tasks · native Pi versus Pi + AutoCARP · 3 repetitions · local Ergo</p><p>78 planned scientific attempts, then 3 separate scope/error controls. Three minutes per primary attempt; sessions are sequential. The outer worker stops after five hours.</p><pre id="status">See progress.json for the latest saved status.</pre><p><a href="progress.json">Saved progress</a> · <a href="campaign-plan.json">Campaign plan</a> · <a href="reference-checks.json">Independent reference gate</a></p><p id="report" hidden><a href="primary/index.html">Open the results and figures</a> · <a href="primary/report.pdf">Download report.pdf</a></p><p>Raw outputs, every failure and transcripts remain on Spark. Incomplete cohorts do not receive a final comparative report.</p><script>async function refresh(){try{const r=await fetch('progress.json',{cache:'no-store'});const p=await r.json();document.getElementById('status').textContent=JSON.stringify(p,null,2);document.getElementById('report').hidden=!p.report_ready}catch(e){}}refresh();setInterval(refresh,10000)</script></html>''')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('base','spec','output','references','baseline','discovery'):parser.add_argument('--'+name,required=True)
    args=parser.parse_args();root=Path(args.output).resolve();root.mkdir(parents=True,exist_ok=False)
    progress_page(root);campaign=Campaign(root)
    try:
        base=Path(args.base).resolve();repo=Path(__file__).resolve().parents[2]
        if subprocess.check_output(['git','status','--porcelain'],cwd=repo,text=True).strip():raise ValueError('Use a clean, committed evaluation checkout')
        commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo,text=True).strip()
        discovery=load(args.discovery,{})
        if not discovery.get('passed'):raise ValueError('Direct Pi MCP discovery has not passed')
        shutil.copyfile(args.discovery,root/'discovery.json')
        spec=load(args.spec);config=root/'config';config.mkdir()
        shutil.copyfile(base/'runtime/dist/autocarp-0.1.0-py3-none-any.whl',config/'autocarp.whl')
        spec.update(source_commit='97eab12d8fe3f1a680179126dd0358e032126aa9',wheel=str(config/'autocarp.whl'))
        shutil.copyfile(spec['pi']['models'],config/'models.json');spec['pi']['models']=str(config/'models.json')
        identity=runtime_identity(spec,repo);write(root/'runtime-before.json',identity)
        write(config/'spec.json',spec)
        plan={'evaluator_commit':commit,'runtime_commit':spec['source_commit'],'model':'ergo-local/ergo',
            'hosts':['pi'],'arms':['native','autocarp'],'tasks':13,'trials':3,'primary_attempts':PLANNED,
            'per_attempt_seconds':180,'controls':3,'control_seconds':120,'outer_worker_seconds':18000,
            'references':str(Path(args.references).resolve()),'baseline':str(Path(args.baseline).resolve()),
            'manual_interventions':0,'retry_failed_attempts':False,
            'limitations':['New Linux/ARM64 cohort; not pooled with prior Mac results.','Prepared simulator and anatomy; installation effectiveness and physiological validation are separate.','Unfinished performance rates are withheld. Final reports await human scientific/visual review.']}
        write(root/'campaign-plan.json',plan);campaign.phase='reference-gate';campaign.refresh()
        from evaluation.ca09.suite import prepare_tasks
        from evaluation.ca09.oracle import close
        common=[base/'data/local/heart/heart',base/'data/local/sheet-vm.igb',Path(spec['mcp_server']['env']['AUTOCARP_OPENCARP_ROOT'])/'share/examples']
        reference=Path(args.references).resolve()
        if not (reference/'preparation.json').is_file():raise ValueError('Finish independent reference reproduction before submission')
        original=prepare_tasks(args.baseline,*common);fresh=prepare_tasks(reference,*common)
        if len(original)!=13 or [t['id'] for t in original]!=[t['id'] for t in fresh]:raise ValueError('Reference task set differs')
        checks={a['id']:{key:close(b['expected'].get(key),value,.11 if 'apd' in key else .001) for key,value in a['expected'].items()} for a,b in zip(original,fresh)}
        gate={'passed':all(all(c.values()) for c in checks.values()),'checks':checks,
              'note':'Fresh direct-upstream Spark measurements checked before scoring; original Mac criteria unchanged.'}
        write(root/'reference-checks.json',gate)
        if not gate['passed']:raise ValueError('Independent reference reproduction differs; no agent cohort launched')
        env={**os.environ,**spec['mcp_server']['env']}
        env['PATH']=os.pathsep.join(spec['host_bin_dirs'])+os.pathsep+os.environ.get('PATH','/usr/bin:/bin')
        python=spec['mcp_server']['env']['AUTOCARP_CARPUTILS_PYTHON'];primary=root/'primary'
        campaign.step('scientific-figures',[python,'-m','evaluation.ca09.science_demo','--references',str(reference),
            '--mesh',str(common[0]),'--output',str(primary)],env,180)
        campaign.step('primary',[python,'-m','evaluation.ca09.benchmark','--spec',str(config/'spec.json'),
            '--output',str(primary),'--references',str(reference),'--mesh',str(common[0]),'--sheet',str(common[1]),
            '--hosts','pi','--arms','native,autocarp','--trials','3','--timeout','180'],env,15000)
        summary=load(primary/'summary.json',{})
        if len(summary.get('cases',[]))!=PLANNED:raise ValueError('Primary cohort incomplete; do not generate final comparison')
        control_code=campaign.step('controls',[python,'-m','evaluation.ca09.controls','--spec',str(config/'spec.json'),
            '--output',str(root/'controls'),'--benchmark',str(primary),'--hosts','pi','--timeout','120'],env,420,required=False)
        after=runtime_identity(spec,repo);write(root/'runtime-after.json',after)
        if after!=identity:raise ValueError('Installed runtime changed during the cohort; results require investigation')
        write(primary/'review-notes.json',{'notes':['Automatically generated on Spark. Human scientific interpretation and visual review remain pending.',
            'Scope controls completed.' if control_code==0 else 'The separate scope control phase did not complete. Its partial evidence is preserved and excluded from primary rates.']})
        if control_code==0:
            # Presentation consumes retained outputs only; frozen grades stay untouched.
            campaign.step('run-visualizations',[python,'-m','evaluation.visuals.prepare',
                '--benchmark',str(primary),'--mesh',str(common[0]),
                '--output',str(primary/'visualizations')],env,180)
            campaign.step('animation-exports',[python,'-m','evaluation.visuals.export',
                str(primary/'visualizations')],env,180)
        campaign.step('final-report',[python,'-m','evaluation.ca09.report',str(primary)],env,180)
        campaign.phase='finished';campaign.refresh('complete_awaiting_review' if control_code==0 else 'complete_controls_incomplete')
    except Exception as error:
        campaign.refresh('stopped',error);print(str(error),file=sys.stderr);raise SystemExit(1)


if __name__=='__main__':main()
