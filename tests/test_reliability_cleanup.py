import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from evaluation.reliability import cleanup as c


class ScopedCleanupTests(unittest.TestCase):
    def test_signaling_rechecks_birth_cwd_and_exclusions(self):
        root=Path('/case');value={'birth':'new','cwd':root,'ppid':1}
        with patch.object(c,'identity',return_value=value),patch.object(c.os,'kill') as kill:
            self.assertFalse(c.signal_owned(root,set(),100,'old',signal.SIGTERM))
            value['cwd']=Path('/case-sibling')
            self.assertFalse(c.signal_owned(root,set(),100,'new',signal.SIGTERM))
            value['cwd']=root
            self.assertFalse(c.signal_owned(root,{100},100,'new',signal.SIGTERM))
            kill.assert_not_called()
            self.assertTrue(c.signal_owned(root,set(),100,'new',signal.SIGTERM))
            kill.assert_called_once_with(100,signal.SIGTERM)

    def test_bad_workspace_cannot_trigger_signals(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(c.sys,'platform','linux'),patch.object(c.os,'kill') as kill:
            root=Path(tmp);alias=root/'alias';alias.symlink_to(root,target_is_directory=True)
            for bad in ('/','relative',alias):
                with self.assertRaises(ValueError):c.cleanup(bad)
            for grace in (-1,3,float('nan'),True):
                with self.assertRaises(ValueError):c.cleanup(root,grace)
            kill.assert_not_called()

    @unittest.skipUnless(sys.platform=='linux','Linux /proc ownership integration')
    def test_detached_case_process_killed_and_sibling_survives(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();ws=root/'case';sibling=root/'sibling';ws.mkdir();sibling.mkdir()
            children=[]
            try:
                for path in (ws,sibling):children.append(subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)'],cwd=path,start_new_session=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL))
                time.sleep(.05);value=c.cleanup(ws,.1)
                self.assertIn(children[0].pid,value['owned_before']);self.assertTrue(value['passed'])
                children[0].wait(timeout=2);self.assertIsNone(children[1].poll())
            finally:
                for p in children:
                    if p.poll() is None:p.terminate()
                    p.wait(timeout=2)
