"""Persistent remote evaluation jobs, with explicit status and scoped stopping.

Run this module on the execution host. tmux owns the worker after SSH exits.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from evaluation.ca09.bounded import Limits, run
from evaluation.ca09.process import processes


def write(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    temporary.replace(path)


def worker(root):
    config = json.loads((root / 'job.json').read_text())
    state = {'state':'running','started_utc':datetime.now(timezone.utc).isoformat(),
             'pid':os.getpid(),'birth':processes()[os.getpid()][1], 'command':config['command']}
    write(root / 'status.json',state)
    try:
        outcome = run(config['command'],config['cwd'],os.environ,
            root/'stdout.jsonl',root/'stderr.log',
            Limits(seconds=config['timeout'],tools=1000000,repeated_calls=1000000),
            ready=lambda:(root/'stop-requested').exists())
        state.update(outcome)
        state['state'] = ('cancelled' if (root/'stop-requested').exists() else
            'succeeded' if outcome['exit_code']==0 else 'failed')
    except Exception as error:
        state.update(state='failed',error=f'{type(error).__name__}: {error}')
    state['finished_utc'] = datetime.now(timezone.utc).isoformat()
    write(root/'status.json',state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='operation',required=True)
    start = sub.add_parser('start')
    start.add_argument('--root',required=True)
    start.add_argument('--name',required=True)
    start.add_argument('--cwd',default=str(Path.cwd()))
    start.add_argument('--timeout',type=float,default=600)
    start.add_argument('command',nargs=argparse.REMAINDER)
    for operation in ('status','stop','worker'):
        p = sub.add_parser(operation);p.add_argument('root')
    args = parser.parse_args();root = Path(args.root).resolve()
    if args.operation == 'start':
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,60}',args.name):parser.error('Use a short alphanumeric job name')
        command = args.command
        if command[:1] == ['--']:command = command[1:]
        if not command or args.timeout<=0:parser.error('A command and positive timeout are required')
        root.mkdir(parents=True,exist_ok=False)
        write(root/'job.json',{'command':command,'cwd':str(Path(args.cwd).resolve()),'timeout':args.timeout})
        write(root/'status.json',{'state':'queued'})
        worker_command = [sys.executable,'-m','evaluation.remote.job','worker',str(root)]
        try:
            subprocess.run(['tmux','new-session','-d','-s','autocarp-'+args.name,'-c',str(Path(__file__).resolve().parents[2]),
                shlex.join(worker_command)],check=True)
        except Exception as error:
            write(root/'status.json',{'state':'launch_failed','error':str(error)});raise
        print(root)
    elif args.operation == 'worker':
        worker(root)
    elif args.operation == 'stop':
        (root/'stop-requested').touch(exist_ok=False)
        print('Stop requested for',root)
    else:
        state=json.loads((root/'status.json').read_text())
        if state['state']=='running':
            live=processes().get(state['pid'])
            if live is None or live[1]!=state['birth']:state['state']='interrupted'
        print(json.dumps(state,indent=2))


if __name__=='__main__':main()
