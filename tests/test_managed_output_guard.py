"""Managed raw trees accept only exact pending coordinator paths."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from autocarp.science import ScienceError
from autocarp.studies import run_study, replay_study
from autocarp.workflow_storage import hashes
from autocarp.workflows import manage_workflow


class ManagedOutputGuardTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()/'managed'
        manage_workflow('create',str(self.root),{'schema_version':1,'title':'Study','components':[{'id':'cell','study_id':'cell-pacing'}]})

    def register(self, path, status='running', study_id='cell-pacing'):
        data = json.loads((self.root/'workflow.json').read_text())
        item = data['components'][0]
        item['study_id'] = study_id
        records = 'replays' if path.startswith('replay/') else 'attempts'
        item[records] = [{'path':path,'status':status}]
        (self.root/'workflow.json').write_text(json.dumps(data))

    def assert_blocked(self, path, study_id='cell-pacing'):
        before = hashes(self.root)
        with patch('autocarp.studies.build_plan') as environment,patch('autocarp.organ.run_organ') as organ,patch('autocarp.studies.subprocess.Popen') as process:
            with self.assertRaises(ScienceError):run_study(study_id,self.root/path)
            environment.assert_not_called();organ.assert_not_called();process.assert_not_called()
        self.assertEqual(hashes(self.root),before)

    def test_parent_sibling_and_nested_replays_are_rejected_without_mutation(self):
        self.register('replay/cell/v001','completed')
        saved = self.root/'replay/cell/v001'
        saved.mkdir(parents=True)
        (saved/'model_header.txt').write_text('preserved header')
        for name in ('replay/cell','replay/cell/v002','replay/cell/v001/nested'):
            with self.subTest(path=name):self.assert_blocked(name)
        self.assert_blocked('original/unregistered')
        self.assert_blocked('original/cell','organ-pacing')

    def test_registered_pending_original_retry_and_replay_reach_execution(self):
        for path in ('original/cell','attempts/cell/attempt-002','replay/cell/v002'):
            with self.subTest(path=path):
                self.register(path)
                before = hashes(self.root)
                with patch('autocarp.studies.build_plan',side_effect=RuntimeError('execution reached')) as environment:
                    with self.assertRaisesRegex(RuntimeError,'execution reached'):run_study('cell-pacing',self.root/path)
                    environment.assert_called_once()
                self.assertEqual(hashes(self.root),before)
        self.register('original/cell',study_id='organ-pacing')
        with patch('autocarp.organ.run_organ',return_value={'executed':True}) as organ:
            self.assertTrue(run_study('organ-pacing',self.root/'original/cell',{'model':'DrouhardRoberge'})['executed'])
            organ.assert_called_once()

    def test_completed_failed_wrong_study_and_symlink_paths_are_refused(self):
        for status in ('completed','failed'):
            self.register('original/cell',status)
            self.assert_blocked('original/cell')
        self.register('original/cell')
        self.assert_blocked('original/cell','apd-restitution')
        (self.root/'original/cell').symlink_to(self.root/'analysis',target_is_directory=True)
        with patch('autocarp.studies.build_plan') as environment:
            with self.assertRaises(ScienceError):run_study('cell-pacing',self.root/'original/cell')
            environment.assert_not_called()

    def test_standalone_outputs_and_unrelated_workflow_file_remain_supported(self):
        original = self.root/'original/cell'
        original.mkdir()
        (original/'study.json').write_text('{"study_id":"cell-pacing","parameters":{}}')
        unrelated = self.root.parent/'unrelated'
        unrelated.mkdir()
        (unrelated/'workflow.json').write_text('{}')
        with patch('autocarp.studies.build_plan',side_effect=RuntimeError('execution reached')):
            for destination in (self.root/'standalone',unrelated/'original/custom'):
                with self.assertRaisesRegex(RuntimeError,'execution reached'):run_study('cell-pacing',destination)
            with self.assertRaisesRegex(RuntimeError,'execution reached'):replay_study(original,self.root/'standalone-replay')

    def test_corrupt_managed_state_fails_closed_and_coordinator_registers_before_entry(self):
        with patch('autocarp.studies.build_plan',side_effect=RuntimeError('execution reached')):
            initial = manage_workflow('run',str(self.root))['components'][0]
            retry = manage_workflow('run',str(self.root),retry=True)['components'][0]
        self.assertEqual(initial['error']['type'],'RuntimeError')
        self.assertEqual(retry['error']['type'],'RuntimeError')
        self.assertEqual(initial['path'],'original/cell')
        self.assertEqual(retry['path'],'attempts/cell/attempt-002')
        (self.root/'workflow.json').write_text('{')
        self.assert_blocked('replay/cell/v001')

    def test_coordinator_registers_replay_before_the_real_frontend(self):
        original = self.root/'original/cell'
        original.mkdir()
        (original/'study.json').write_text('{"study_id":"cell-pacing","parameters":{}}')
        data = json.loads((self.root/'workflow.json').read_text())
        data['components'][0]['attempts'] = [{'path':'original/cell','status':'completed'}]
        (self.root/'workflow.json').write_text(json.dumps(data))
        with patch('autocarp.studies.build_plan',side_effect=RuntimeError('execution reached')) as environment:
            result = manage_workflow('replay',str(self.root))['components'][0]
            environment.assert_called_once()
        self.assertEqual(result['path'],'replay/cell/v001')
        self.assertEqual(result['error']['type'],'RuntimeError')
        self.assertEqual((original/'study.json').read_text(),'{"study_id":"cell-pacing","parameters":{}}')
