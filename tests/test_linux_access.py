"""Real Linux kernel checks; macOS uses its existing platform adapter."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

LAUNCHER = Path(__file__).resolve().parents[1] / 'evaluation/ca09/linux_access.py'


@unittest.skipUnless(sys.platform == 'linux', 'Linux Landlock integration')
class LinuxIsolationTests(unittest.TestCase):
    def test_case_writes_inputs_readonly_grader_hidden_and_rules_inherited(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            case = root / 'case';case.mkdir()
            inputs = root / 'inputs';inputs.mkdir()
            source = inputs / 'raw.dat';source.write_text('original')
            grader = root / 'grader.py';grader.write_text('private answer')
            runtime = root / 'plugin';runtime.mkdir()
            plugin = runtime / 'plugin.py';plugin.write_text('plugin')
            (case / 'alias').symlink_to(grader)
            policy = {'project':str(root), 'read':[str(case),str(inputs)], 'write':[str(case)]}
            policy_file = root / 'policy.json';policy_file.write_text(json.dumps(policy))
            code = '''from pathlib import Path
import subprocess,sys
case,source,grader,plugin=map(Path,sys.argv[1:])
assert source.read_text()=="original"
(case/"result.json").write_text("{}")
for p in [grader,plugin,case/"alias"]:
 try:p.read_text()
 except PermissionError:pass
 else:raise AssertionError("Forbidden read succeeded: "+str(p))
for p in [source,grader]:
 try:p.write_text("changed")
 except PermissionError:pass
 else:raise AssertionError("Forbidden write succeeded: "+str(p))
assert subprocess.run(["cat",str(grader)],capture_output=True).returncode!=0
'''
            result = subprocess.run([sys.executable,str(LAUNCHER),str(policy_file),sys.executable,'-c',code,
                str(case),str(source),str(grader),str(plugin)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(source.read_text(),'original')
            self.assertEqual(grader.read_text(),'private answer')
            policy['read'].append(str(runtime));policy_file.write_text(json.dumps(policy))
            result = subprocess.run([sys.executable,str(LAUNCHER),str(policy_file),'cat',str(plugin)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(result.stdout,'plugin')
