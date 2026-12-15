"""Short development checks with explicit stopping reasons and real exit codes."""
from dataclasses import dataclass,asdict
import json
import os
from pathlib import Path
import signal
import subprocess
import time
from evaluation.ca09.process import descendants,processes,terminate


@dataclass(frozen=True)
class Limits:
    seconds: float=60
    tools: int=30
    repeated_calls: int=4
    stable_seconds: float=.5


def complete_events(source,target):
    """Keep raw logs intact; an expected controlled stop may truncate one event."""
    dropped=0
    with Path(source).open(errors='replace') as src,Path(target).open('w') as dst:
        for line in src:
            try:
                value=json.loads(line)
                if not isinstance(value,dict) or not isinstance(value.get('type'),str):raise ValueError('Not an event')
            except ValueError:dropped+=1;continue
            dst.write(line.rstrip('\n')+'\n')
    return dropped


def artifact_version(workspace):
    root=Path(workspace);result=[]
    for p in root.rglob('*'):
        if {'.git','.agents','inputs'}.intersection(p.relative_to(root).parts):continue
        if p.is_symlink() or not p.is_file() or p.suffix not in ('.json','.csv','.png','.bin','.igb','.sv','.dat'):continue
        try:s=p.stat();result.append((str(p.relative_to(root)),s.st_size,s.st_mtime_ns))
        except FileNotFoundError:pass
    return tuple(sorted(result))


def run(command,workspace,env,stdout,stderr,limits=Limits(),ready=lambda:False,progress=lambda:None):
    if limits.seconds<=0 or limits.tools<1 or limits.repeated_calls<2:raise ValueError('Invalid runtime limits')
    start=time.monotonic();wall=time.time();offset=0;buffer='';calls=0;repeats=0;last_call=None;last_progress=None
    ready_since=None;ready_version=None;last_probe=0;known={};reason='process_exit'
    stdout=Path(stdout);stderr=Path(stderr)
    with stdout.open('wb') as output,stderr.open('wb') as errors:
        process=subprocess.Popen(command,cwd=workspace,env=env,stdin=subprocess.DEVNULL,stdout=output,stderr=errors,start_new_session=True)
        while True:
            now=time.monotonic();elapsed=now-start
            with stdout.open() as f:
                f.seek(offset);chunk=f.read();offset=f.tell()
            lines=(buffer+chunk).split('\n');buffer=lines.pop()
            version=progress()
            for line in lines:
                try:event=json.loads(line)
                except ValueError:continue
                if not isinstance(event,dict):continue
                if event.get('type')=='tool_execution_start':name=event.get('toolName');args=event.get('args')
                elif event.get('type')=='tool_use':
                    part=event.get('part',{});name=part.get('tool');args=part.get('state',{}).get('input')
                else:continue
                calls+=1;signature=json.dumps([name,args],sort_keys=True)
                repeats=repeats+1 if signature==last_call and version==last_progress else 1
                last_call=signature;last_progress=version
            valid=ready()
            if valid:
                if ready_since is None or version!=ready_version:ready_since=now;ready_version=version
                if now-ready_since>=limits.stable_seconds:reason='evidence_ready';break
            else:ready_since=None
            if abs((time.time()-wall)-elapsed)>5:reason='clock_gap';break
            if elapsed>=limits.seconds:reason='time_limit';break
            if calls>=limits.tools:reason='tool_limit';break
            if repeats>=limits.repeated_calls:reason='repeated_call_without_artifact_progress';break
            if process.poll() is not None:break
            if now-last_probe>.5:known=descendants(process.pid,processes());last_probe=now
            time.sleep(.05)
        if process.poll() is None:
            known.update(descendants(process.pid,processes()));terminate(known)
            try:os.killpg(process.pid,signal.SIGTERM)
            except ProcessLookupError:pass
            try:process.wait(timeout=1)
            except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait()
        else:
            table=processes();terminate({p for p,birth in known.items() if p in table and table[p][1]==birth})
    result={'exit_code':process.returncode,'stop_reason':reason,'duration_s':time.monotonic()-start,
        'tool_calls_observed':calls,'evidence_ready':bool(ready()),'limits':asdict(limits)}
    stderr.with_name('termination.json').write_text(json.dumps(result,indent=2)+'\n')
    return result
