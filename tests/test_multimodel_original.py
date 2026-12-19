import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from evaluation.multimodel.original import original_tasks,frozen_grader_files,select_original_tasks,BREADTH_TASK_IDS
from evaluation.multimodel.run import prepare_attempt


class OriginalBenchmarkTests(unittest.TestCase):
    def test_broader_coverage_preserves_all_six_fixed_task_objects_and_budgets(self):
        tasks=[{'id':name,'seconds':300+i,'prompt':'unchanged'+name} for i,name in enumerate(BREADTH_TASK_IDS)]
        selected=select_original_tasks(tasks,'breadth')
        self.assertEqual(len(selected),6)
        for left,right in zip(tasks,selected):self.assertIs(left,right)
        with self.assertRaises(ValueError):select_original_tasks(tasks[:-1],'breadth')
        with self.assertRaises(ValueError):select_original_tasks(tasks,'unknown')

    def test_modified_baseline_is_rejected_before_task_preparation(self):
        for raw in (b'{}',b'{"protocol":{"tasks":[]},"cases":[]}'):
            with self.assertRaisesRegex(ValueError,'immutable CA-16'):original_tasks(raw)

    def test_original_preparation_does_not_inject_new_contract_or_rewrite_prompt(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);reference=root/'reference.md';reference.write_text('original reference\n')
            task={'prompt':'Write answer.json, not a replacement contract.'};command=['pi',task['prompt']];env={}
            with patch('evaluation.multimodel.run.host_command',return_value=(root,command,env)) as host,patch('evaluation.multimodel.run.write_contract') as contract,patch('evaluation.multimodel.run.completion_prompt') as rewrite:
                actual=prepare_attempt({},root,task,'revised_plugin','ca16')
            self.assertIs(actual[1],command);self.assertEqual(reference.read_text(),'original reference\n');self.assertFalse((root/'completion-contract.md').exists())
            self.assertIs(host.call_args.args[2],task);contract.assert_not_called();rewrite.assert_not_called()

    def test_newer_protocol_keeps_its_existing_preparation(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'reference.md').write_text('reference\n')
            with patch('evaluation.multimodel.run.host_command',return_value=(root,['pi'],{})),patch('evaluation.multimodel.run.write_contract') as contract,patch('evaluation.multimodel.run.completion_prompt',return_value=['new']) as rewrite:
                result=prepare_attempt({},root,{},'revised_plugin','ca18')
            contract.assert_called_once();rewrite.assert_called_once_with(['pi']);self.assertEqual(result[1],['new'])
            self.assertIn('--tol 0.0001',(root/'reference.md').read_text())

    def test_original_scientific_dependency_edit_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'rules.py';original=b'original scientific rules\n';path.write_bytes(original)
            with patch('evaluation.multimodel.original.FROZEN_FILES',('rules.py',)),patch('evaluation.multimodel.original.subprocess.check_output',return_value=original):
                self.assertEqual(frozen_grader_files(root),{'rules.py':hashlib.sha256(original).hexdigest()})
                path.write_bytes(b'relaxed rules\n')
                with self.assertRaisesRegex(ValueError,'dependency changed'):frozen_grader_files(root)
