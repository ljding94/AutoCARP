"""Persistent status and stopping affect only the job's own process tree."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest


class RemoteJobTests(unittest.TestCase):
    def worker(self,root,command):
        (root/'job.json').write_text(json.dumps({'command':command,'cwd':str(root),'timeout':10}))
        return subprocess.Popen([sys.executable,'-m','evaluation.remote.job','worker',str(root)],
            stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True)

    def test_nonzero_command_retains_failure_status_and_log(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            worker=self.worker(root,[sys.executable,'-u','-c','print("kept log");raise SystemExit(7)'])
            _,error=worker.communicate(timeout=5)
            self.assertEqual(worker.returncode,0,error)
            status=json.loads((root/'status.json').read_text())
            self.assertEqual(status['state'],'failed');self.assertEqual(status['exit_code'],7)
            self.assertIn('kept log',(root/'stdout.jsonl').read_text())

    def test_stop_kills_owned_detached_child_and_preserves_unrelated_process(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            sentinel=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)'])
            script='''import json,subprocess,sys,time
from pathlib import Path
p=subprocess.Popen([sys.executable,"-c","import time;time.sleep(30)"],start_new_session=True)
Path("child.json").write_text(json.dumps({"pid":p.pid}))
time.sleep(30)
'''
            worker=self.worker(root,[sys.executable,'-u','-c',script])
            child=None
            try:
                deadline=time.monotonic()+5
                while not (root/'child.json').exists() and time.monotonic()<deadline:time.sleep(.05)
                child=json.loads((root/'child.json').read_text())['pid']
                (root/'stop-requested').touch()
                _,error=worker.communicate(timeout=5)
                self.assertEqual(worker.returncode,0,error)
                status=json.loads((root/'status.json').read_text())
                self.assertEqual(status['state'],'cancelled')
                ps=subprocess.run(['ps','-p',str(child),'-o','stat='],capture_output=True,text=True)
                self.assertTrue(ps.returncode!=0 or ps.stdout.strip().startswith('Z'),ps.stdout)
                self.assertIsNone(sentinel.poll(),'Stopping a job must not terminate unrelated sessions')
            finally:
                sentinel.terminate();sentinel.wait(timeout=3)
                if worker.poll() is None:worker.terminate();worker.wait(timeout=3)
                if child:
                    try:os.kill(child,signal.SIGKILL)
                    except ProcessLookupError:pass
