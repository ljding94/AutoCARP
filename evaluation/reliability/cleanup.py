"""Case-scoped Linux orphan cleanup. Never signal a process group."""
import math
import os
from pathlib import Path
import signal
import sys
import time


def identity(pid):
    """Identity and cwd from /proc, guarded against PID reuse during reads."""
    try:
        proc=Path('/proc')/str(pid)
        if proc.stat().st_uid!=os.getuid():return None
        def fields():return (proc/'stat').read_text().rsplit(')',1)[1].split()
        first=fields()
        if first[0] in ('Z','X'):return None
        cwd=(proc/'cwd').resolve(strict=True)
        second=fields()
        if first[19]!=second[19] or proc.stat().st_uid!=os.getuid() or second[0] in ('Z','X'):return None
        return {'birth':second[19],'ppid':int(second[1]),'cwd':cwd}
    except (OSError,ValueError,IndexError):return None


def ancestors():
    excluded={1,os.getpid()};pid=os.getpid()
    while (value:=identity(pid)) and value['ppid']>1 and value['ppid'] not in excluded:
        pid=value['ppid'];excluded.add(pid)
    return excluded


def scan(root,excluded):
    selected={}
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():continue
        pid=int(entry.name)
        if pid in excluded:continue
        value=identity(pid)
        if value and value['cwd'].is_relative_to(root):selected[pid]=value['birth']
    return selected


def signal_owned(root,excluded,pid,birth,sig):
    value=identity(pid)
    if pid in excluded or pid<2 or not value or value['birth']!=birth or not value['cwd'].is_relative_to(root):return False
    try:os.kill(pid,sig);return True
    except (ProcessLookupError,PermissionError):return False


def cleanup(workspace,grace_s=.5):
    if sys.platform!='linux':raise RuntimeError('Scoped cleanup requires Linux')
    root=Path(workspace)
    if not root.is_absolute() or root.is_symlink() or not root.is_dir() or root.resolve()==Path('/'):
        raise ValueError('A fresh absolute non-symlink case workspace is required')
    if isinstance(grace_s,bool) or not isinstance(grace_s,(int,float)) or not math.isfinite(grace_s) or not 0<=grace_s<=2:
        raise ValueError('Cleanup grace must be finite and in [0,2]')
    root=root.resolve();excluded=ancestors();before=scan(root,excluded);signaled=[]
    def send(candidates,sig):
        for pid,birth in candidates.items():
            if signal_owned(root,excluded,pid,birth,sig):signaled.append({'pid':pid,'birth':birth,'signal':int(sig)})
    send(before,signal.SIGTERM)
    if before and grace_s:time.sleep(grace_s)
    # Rescan: a case-owned worker can fork while receiving TERM. New children
    # are eligible only through the same independent uid/cwd/birth checks.
    send(scan(root,excluded),signal.SIGKILL)
    deadline=time.monotonic()+1
    remaining=scan(root,excluded)
    while remaining and time.monotonic()<deadline:
        send(remaining,signal.SIGKILL);time.sleep(.02);remaining=scan(root,excluded)
    return {'owned_before':sorted(before),'pids_signaled':signaled,'remaining':sorted(remaining),
            'passed':not remaining,'case_processes_alive_at_agent_exit':bool(before),
            'scope':'Same uid, fresh case cwd, PID birth checked before every signal; no group signals.'}
