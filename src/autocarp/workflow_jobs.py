"""Detached, bounded orchestration of an explicitly frozen workflow plan."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

from autocarp.science import ScienceError, fingerprint
from autocarp.workflow_storage import locked,write_json

ACTIVE={'queued','running'}


def _directory(root,job_id):
    if not isinstance(job_id,str) or not re.fullmatch('[a-f0-9]{32}',job_id):raise ScienceError('Invalid workflow job identifier')
    root=Path(root).resolve();path=root/'evidence/jobs'/job_id
    if path.is_symlink() or not path.resolve().is_relative_to(root):raise ScienceError('Workflow job path escapes workspace')
    return path


def _read(root):
    pointer=Path(root)/'workflow-job.json'
    if not pointer.is_file():return None
    if pointer.is_symlink():raise ScienceError('Workflow job pointer must not be a symlink')
    job_id=json.loads(pointer.read_text())['job_id'];directory=_directory(root,job_id);state=directory/'status.json'
    if state.is_symlink():raise ScienceError('Workflow job state must not be a symlink')
    return json.loads(state.read_text())


def _alive(pid):
    if not isinstance(pid,int) or isinstance(pid,bool) or pid<2:return False
    if pid==os.getpid():return True
    try:
        os.kill(pid,0)
        try:
            if os.waitpid(pid,os.WNOHANG)[0]==pid:return False
        except ChildProcessError:pass
        status=Path('/proc')/str(pid)/'stat'
        if status.is_file():return status.read_text().split(')',1)[1].strip().split()[0] not in ('Z','X')
        try:probe=subprocess.run(['ps','-p',str(pid),'-o','stat='],text=True,capture_output=True)
        except OSError:return True
        return not (probe.returncode==0 and probe.stdout.lstrip().startswith('Z'))
    except (ProcessLookupError,FileNotFoundError):return False
    except PermissionError:return True  # Fail closed; never kill or duplicate an unknown process.


def active(root):
    state=_read(root)
    return bool(state and state['state'] in ACTIVE and (_alive(state.get('pid')) or (state['state']=='queued' and time.time()-state['created_unix']<10)))


def _compact(root,state):
    if state is None:return {'workspace':str(root),'state':'not_started','next_action':{'action':'advance','workspace':str(root)}}
    result={k:state.get(k) for k in ('job_id','state','revision','phase','completed_steps','total_steps','failure','pid','created_unix','finished_unix')}
    if state['state'] in ACTIVE and not active(root):result['state']='interrupted';result['failure']='Worker is no longer identifiable. Inspect status/recover; no automatic rerun was started.'
    end=state.get('finished_unix') or time.time()
    result.update(workspace=str(root),elapsed_s=max(0,end-state['created_unix']),ready_for_report=state['state']=='completed',
                  private_status_path=str(_directory(root,state['job_id'])/'status.json'),
                  scientific_verification='not_performed')
    if result['state'] in ACTIVE:result['next_action']={'action':'poll','workspace':str(root),'since_revision':state['revision'],'wait_s':30}
    elif result['state']=='completed':result['next_action']={'action':'brief','workspace':str(root)}
    else:result['next_action']={'action':'status','workspace':str(root)}
    return result


def poll(root,wait_s=0,since_revision=None):
    if isinstance(wait_s,bool) or not isinstance(wait_s,(int,float)) or not math.isfinite(wait_s) or not 0<=wait_s<=30:raise ScienceError('Polling wait must be between 0 and 30 seconds')
    if since_revision is not None and (isinstance(since_revision,bool) or not isinstance(since_revision,int) or since_revision<0):raise ScienceError('since_revision must be a nonnegative integer')
    deadline=time.monotonic()+wait_s
    while True:
        state=_read(root);result=_compact(root,state)
        if since_revision is None or result['state'] not in ACTIVE or result['revision']!=since_revision or time.monotonic()>=deadline:return result
        time.sleep(min(.25,max(0,deadline-time.monotonic())))


def start(root,data,timeout_s,retry,budget_s):
    """Called while holding the workspace lock. Worker waits for its handoff."""
    if isinstance(budget_s,bool) or not isinstance(budget_s,(int,float)) or not math.isfinite(budget_s) or not 1<=budget_s<=14400:raise ScienceError('Workflow budget must be in [1,14400] seconds')
    previous=_read(root)
    if active(root):return _compact(root,previous)
    if previous and previous['state']=='completed' and (_directory(root,previous['job_id'])/'replay-summary.json').is_file() and all(c['attempts'] and c['attempts'][-1]['status']=='completed' and c['analysis'] and c['analysis'][-1]['status']=='completed' and c['replays'] and c['replays'][-1]['status']=='completed' for c in data['components']):return _compact(root,previous)
    for item in data['components']:
        if item['attempts'] and item['attempts'][-1]['status']=='running':raise ScienceError('Recover the interrupted component before starting another workflow job')
    job_id=uuid.uuid4().hex;directory=_directory(root,job_id);directory.mkdir(parents=True,exist_ok=False)
    state={'schema_version':1,'job_id':job_id,'state':'queued','revision':0,'phase':None,'completed_steps':0,'total_steps':3*len(data['components']),
           'created_unix':time.time(),'plan_sha256':data['plan_sha256'],'timeout_s':timeout_s,'retry':retry,'budget_s':budget_s,'pid':None,
           'source_files':{name:fingerprint(Path(__file__).with_name(name))['sha256'] for name in ('workflow_jobs.py','workflows.py','workflow_facts.py','studies.py','organ.py','science.py','study_visuals.py','plotting.py','study_evidence.py','workflow_reports.py')}}
    write_json(directory/'status.json',state);write_json(Path(root)/'workflow-job.json',{'job_id':job_id})
    env={**os.environ,'PYTHONPATH':os.pathsep.join((str(Path(__file__).resolve().parent.parent),os.environ.get('PYTHONPATH','')))}
    command=[sys.executable,'-m','autocarp.workflow_jobs',str(root),job_id]
    try:
        with (directory/'stdout.log').open('wb') as stdout,(directory/'stderr.log').open('wb') as stderr:
            process=subprocess.Popen(command,cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,start_new_session=True,close_fds=True)
        state['pid']=process.pid;write_json(directory/'status.json',state)
    except OSError as error:
        state.update(state='failed',failure='Worker could not be launched: '+str(error),finished_unix=time.time(),revision=1);write_json(directory/'status.json',state)
    return _compact(root,state)


def worker(root,job_id):
    from autocarp.workflows import _load,_check,_run,_analyze,_replay
    root=Path(root).resolve();directory=_directory(root,job_id);path=directory/'status.json';state=None
    # Wait only for the launch handshake; scientific phases never auto-retry.
    deadline=time.monotonic()+10
    while True:
        state=json.loads(path.read_text())
        if state.get('pid')==os.getpid():break
        if time.monotonic()>=deadline:raise ScienceError('Launch handshake expired before any scientific stage')
        time.sleep(.05)
    def save(**values):
        state.update(values);state['revision']+=1;write_json(path,state)
    try:
        while True:
            try:
                lock=locked(root);lock.__enter__();break
            except ScienceError:
                if time.monotonic()>=deadline:raise ScienceError('Workspace handoff stayed busy; no scientific stage was started')
                time.sleep(.05)
        try:
            if _read(root)['job_id']!=job_id:raise ScienceError('Workflow job ownership changed')
            state['started_unix']=time.time();save(state='running')
            expires=time.monotonic()+state['budget_s'];items=_load(root)['components']
            for stage in ('run','analyze','replay'):
                for selected in items:
                    remaining=expires-time.monotonic()
                    if remaining<=0:raise ScienceError('Workflow time budget exhausted before the next stage; no automatic retry')
                    if any(fingerprint(Path(__file__).with_name(name))['sha256']!=value for name,value in state['source_files'].items()):raise ScienceError('Installed scientific code changed during the job; start with a stable installation')
                    data=_load(root);_check(root,data)
                    if data['plan_sha256']!=state['plan_sha256']:raise ScienceError('Frozen plan differs from the submitted job')
                    item=next(c for c in data['components'] if c['id']==selected['id'])
                    save(phase={'stage':stage,'component':item['id']})
                    if stage=='run':record=_run(root,data,item,min(state['timeout_s'],remaining),state['retry'])
                    elif stage=='analyze':record=_analyze(root,data,item)
                    else:record=_replay(root,data,item,min(state['timeout_s'],remaining),state['retry'])
                    if record.get('status')!='completed':
                        save(state='failed',failure={'stage':stage,'component':item['id'],'detail':record.get('error') or record.get('result_contract',{}).get('issues')},finished_unix=time.time());return
                    save(completed_steps=state['completed_steps']+1)
            final=_load(root);_check(root,final)
            if any(fingerprint(Path(__file__).with_name(name))['sha256']!=value for name,value in state['source_files'].items()):raise ScienceError('Installed scientific code changed before final checkpoint')
            if any(not c['attempts'] or c['attempts'][-1]['status']!='completed' or not c['analysis'] or c['analysis'][-1]['status']!='completed' or not c['replays'] or c['replays'][-1]['status']!='completed' for c in final['components']):raise ScienceError('A scientific stage did not persist its completed checkpoint')
            evidence=[c['replays'][-1] for c in final['components']]
            aggregate={'schema_version':1,'job_id':job_id,'plan_sha256':state['plan_sha256'],'source_files':state['source_files'],'original_preserved':all(r.get('original_preserved') is True for r in evidence),'numerical_replay_equal':all(r.get('status')=='completed' and r.get('numerical_equality') and all(r['numerical_equality'].values()) for r in evidence),'components':[{'id':c['id'],'evidence':fingerprint(root/c['replays'][-1]['path']/'managed-replay.json')} for c in final['components']],'scientific_verification':'not_performed'}
            write_json(directory/'replay-summary.json',aggregate)
            save(state='completed',phase=None,aggregate_path=str((directory/'replay-summary.json').relative_to(root)),finished_unix=time.time())
        finally:lock.__exit__(None,None,None)
    except Exception as error:
        save(state='failed',failure={'type':type(error).__name__,'message':str(error)},finished_unix=time.time())


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('workspace');p.add_argument('job_id');a=p.parse_args();worker(a.workspace,a.job_id);sys.exit(0 if _read(a.workspace)['state']=='completed' else 1)
