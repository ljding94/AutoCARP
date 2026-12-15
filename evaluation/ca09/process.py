"""Bound a host attempt and its simulator descendants, including new sessions."""
import os
import json
import signal
import subprocess
import time


def processes():
    output=subprocess.check_output(['ps','-axo','pid=,ppid=,lstart='],text=True)
    return {int(a):(int(b),birth) for a,b,birth in (line.split(None,2) for line in output.splitlines())}


def descendants(root,table):
    parents={pid:entry[0] for pid,entry in table.items()}
    selected={root};previous=0
    while len(selected)!=previous:
        previous=len(selected);selected.update(p for p,parent in parents.items() if parent in selected)
    return {pid:table[pid][1] for pid in selected-{root}}


def terminate(pids):
    for sig in (signal.SIGTERM,signal.SIGKILL):
        for pid in pids:
            try:os.kill(pid,sig)
            except ProcessLookupError:pass
        if sig==signal.SIGTERM and pids:time.sleep(.2)


def run_process(command,workspace,env,stdout,stderr,timeout):
    started=time.monotonic();wall_started=time.time();known={}
    def finish(code):
        awake=time.monotonic()-started;wall=time.time()-wall_started
        timing={'exit_code':code,'duration_wall_s':wall,'duration_monotonic_s':awake,
                'clock_gap_s':wall-awake,'suspension_or_clock_jump':abs(wall-awake)>5}
        stderr.with_name('timing.json').write_text(json.dumps(timing,indent=2)+'\n')
        return code,wall
    with stdout.open('wb') as out,stderr.open('wb') as err:
        process=subprocess.Popen(command,cwd=workspace,env=env,stdout=out,stderr=err,
            stdin=subprocess.DEVNULL,start_new_session=True)
        last_probe=0
        while process.poll() is None:
            elapsed=time.monotonic()-started
            wall_elapsed=time.time()-wall_started
            if elapsed-last_probe>.5:
                known=descendants(process.pid,processes());last_probe=elapsed
            if wall_elapsed>=timeout or abs(wall_elapsed-elapsed)>5:
                known.update(descendants(process.pid,processes()))
                terminate(known)
                try:os.killpg(process.pid,signal.SIGTERM)
                except ProcessLookupError:pass
                try:process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid,signal.SIGKILL);process.wait()
                return finish(124)
            time.sleep(.1)
        # A normally finished agent must not leave background simulations running
        # into the next case. Verify PID ancestry while it is alive above.
        running=processes()
        terminate({pid for pid,birth in known.items() if pid in running and running[pid][1]==birth})
        return finish(process.returncode)
