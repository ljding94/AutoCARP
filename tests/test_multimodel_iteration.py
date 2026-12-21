import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from evaluation.multimodel import iteration as loop


def case(model, tid, passed=True):
    return {'model': model, 'task_id': tid, 'arm': 'revised_plugin', 'trial': 1,
            'family': 'test', 'passed': passed, 'failure_class': 'accepted' if passed else 'scientific_or_deliverable_mismatch',
            'duration_s': 2, 'tool_calls': 3, 'model_calls': 1,
            'usage': {'input': 10, 'output': 2, 'cacheRead': 1, 'cacheWrite': 0},
            'usage_coverage': {'complete': True}, 'cleanup_passed': True, 'inputs_unchanged': True,
            'execution_integrity': {'cleanup_passed': True}, 'checks': {'inputs_unchanged': True}}


class IterationTests(unittest.TestCase):
    def test_exact_subset_preserves_objects_prompts_and_limits(self):
        tasks = [{'id': 'a', 'prompt': 'original', 'seconds': 900}, {'id': 'b'}]
        self.assertIs(loop.select_tasks(tasks, ['a'])[0], tasks[0])
        for ids in ([], ['a', 'a'], ['missing']):
            with self.assertRaises(ValueError):
                loop.select_tasks(tasks, ids)
        with self.assertRaises(ValueError):
            loop.select_tasks(tasks + [tasks[0]], ['a'])

    def test_diagnostic_gate_requires_both_sentinels_integrity_and_eight_records(self):
        records = [case(m, tid) for m, ids in loop.DIAGNOSTIC.items() for tid in ids]
        self.assertTrue(loop.diagnostic_gate(records))
        records[0]['passed'] = False
        self.assertTrue(loop.diagnostic_gate(records))
        records[-1]['passed'] = False  # Gemma tissue sentinel.
        self.assertFalse(loop.diagnostic_gate(records))
        records[0]['passed'] = True
        self.assertFalse(loop.diagnostic_gate(records))
        records[-1]['passed'] = True
        records[0]['interrupted'] = True
        self.assertFalse(loop.diagnostic_gate(records))
        records[0]['interrupted'] = False
        records[0]['inputs_unchanged'] = False
        self.assertFalse(loop.diagnostic_gate(records))
        self.assertFalse(loop.diagnostic_gate(records[:-1]))

    def test_reserved_panel_is_disjoint_and_hard_limit_bounds_total_attempts(self):
        self.assertFalse(set(loop.CONFIRMATION) & set(sum(loop.DIAGNOSTIC.values(), [])))
        self.assertEqual(loop.MAX_CANDIDATES * 8 + len(loop.CONFIRMATION) * 2, 36)
        self.assertEqual(loop.MAX_WALL_S, 21600)
        self.assertIn('trace-real-window', loop.CONFIRMATION)

    def test_append_only_and_plan_mutation_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            loop.save_new(root / 'plan.json', {'frozen': True})
            loop.save_new(root / 'plan-seal.json', {'sha256': loop.sha(root / 'plan.json')})
            with self.assertRaises(FileExistsError):
                loop.save_new(root / 'plan.json', {})
            (root / 'plan.json').write_text('{}')
            with self.assertRaisesRegex(ValueError, 'plan changed'):
                loop.checked_plan(root)

    def fixture(self, root):
        plan = {'max_wall_s': 21600, 'diagnostic': loop.DIAGNOSTIC,
                'confirmation': loop.CONFIRMATION, 'seconds': {tid: 1 for tid in set(sum(loop.DIAGNOSTIC.values(), []) + loop.CONFIRMATION)}}
        loop.save_new(root / 'plan.json', {'scope': 'known', **plan})
        loop.save_new(root / 'release.json', {'helper_inference_finished': True, 'candidate_frozen': True, 'candidate_commit': 'frozen'})
        folder = root / 'candidates' / '01'
        loop.save_new(folder / 'required-suite.json', {'passed': True})
        loop.save_new(folder / 'candidate.json', {'seal': {'candidate_commit': 'frozen'}})
        return plan, {'seal': {'candidate_commit': 'frozen'}}

    def test_driver_resumes_completed_cases_without_retry_and_reports_models_separately(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan, candidate = self.fixture(root)
            launched = []

            def launch(command, log, timeout):
                self.assertEqual(command[2], loop.MODULE)
                model = command[command.index('--model') + 1]
                tid = command[command.index('--task') + 1]
                launched.append((model, tid))
                folder = Path(log).parent
                loop.save_new(folder / 'cohort' / 'summary.json', {'cases': [case(model, tid, len(launched) != 1)]})
                return 0

            with patch.object(loop, 'checked_plan', return_value=(plan, [])), patch.object(loop, 'checked_candidate', return_value=(candidate, {})), patch.object(loop, 'run_process', side_effect=launch):
                first = loop.execute(root, '01', 'diagnostic', root / 'release.json')
                second = loop.execute(root, '01', 'diagnostic', root / 'release.json')
            self.assertEqual(len(launched), 8)
            self.assertEqual(first, second)
            self.assertTrue(first['diagnostic_gate_passed'])
            # Both accepted and failed cases consume immutable slots.
            self.assertEqual(sum(not r['passed'] for r in loop.outcomes(root, '01', 'diagnostic')), 1)
            report = loop.status(root)['candidates']['01']['phases']['diagnostic']
            self.assertEqual(report['ergo']['attempts'], 4)
            self.assertEqual(report['ergo']['passed'], 3)
            self.assertEqual(report['gemma31b']['passed'], 4)
            self.assertEqual(report['ergo']['resources']['duration_s']['sum'], 8)
            self.assertEqual(report['ergo']['successful_attempt_resources']['duration_s']['sum'], 6)

    def test_no_launch_without_release_or_after_stop_or_insufficient_wall_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan, candidate = self.fixture(root)
            with patch.object(loop, 'checked_plan', return_value=(plan, [])), patch.object(loop, 'checked_candidate', return_value=(candidate, {})), patch.object(loop, 'run_process') as launch:
                loop.save_new(root / 'bad-release.json', {'candidate_commit': 'frozen'})
                with self.assertRaisesRegex(ValueError, 'helpers-finished'):
                    loop.execute(root, '01', 'diagnostic', root / 'bad-release.json')
                with patch.object(loop, 'remaining', return_value=180):
                    result = loop.execute(root, '01', 'diagnostic', root / 'release.json')
                self.assertEqual(result['state'], 'wall_budget_exhausted')
                loop.save_new(root / 'STOP', {})
                with self.assertRaisesRegex(ValueError, 'Stop requested'):
                    loop.execute(root, '01', 'diagnostic', root / 'release.json')
                launch.assert_not_called()

    def test_confirmation_cannot_bypass_complete_diagnostic_or_switch_winner(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan, candidate = self.fixture(root)
            with patch.object(loop, 'checked_plan', return_value=(plan, [])), patch.object(loop, 'checked_candidate', return_value=(candidate, {})), patch.object(loop, 'run_process') as launch:
                with self.assertRaisesRegex(ValueError, 'Confirmation requires'):
                    loop.execute(root, '01', 'confirmation', root / 'release.json')
                records = [case(m, tid) for m, ids in loop.DIAGNOSTIC.items() for tid in ids]
                loop.save_new(root / 'candidates' / '01' / 'reflection.json', {})
                loop.save_new(root / 'confirmation-choice.json', {'candidate': '02'})
                with patch.object(loop, 'outcomes', return_value=records):
                    with self.assertRaisesRegex(ValueError, 'Only one frozen winner'):
                        loop.execute(root, '01', 'confirmation', root / 'release.json')
                launch.assert_not_called()

    def test_interrupted_attempt_is_closed_as_failure_never_retried(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan, candidate = self.fixture(root)
            folder = root / 'candidates' / '01' / 'diagnostic' / 'ergo' / loop.DIAGNOSTIC['ergo'][0]
            loop.save_new(folder / 'started.json', {'started_unix': 100})
            with patch.object(loop, 'checked_plan', return_value=(plan, [])), patch.object(loop, 'checked_candidate', return_value=(candidate, {})), patch.object(loop, 'run_process') as launch:
                with self.assertRaisesRegex(ValueError, 'Recovered interrupted'):
                    loop.execute(root, '01', 'diagnostic', root / 'release.json')
                record = loop.load(folder / 'result.json')
                self.assertFalse(record['passed'])
                self.assertIsNone(record['duration_s'])
                self.assertFalse(record['usage_coverage']['complete'])
                with self.assertRaisesRegex(ValueError, 'cleanup failure'):
                    loop.execute(root, '01', 'diagnostic', root / 'release.json')
                launch.assert_not_called()

    def test_resume_does_not_replenish_deadline(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            loop.save_new(root / 'started.json', {'deadline_unix': 200})
            self.assertEqual(loop.remaining(root, {'max_wall_s': 21600}, now=150), 50)
            self.assertEqual(loop.remaining(root, {'max_wall_s': 21600}, now=250), 0)

    def test_candidate_record_and_runtime_mutations_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            spec = root / 'private-spec.json'
            loop.save_new(spec, {})
            record = {'spec_path': str(spec), 'spec_sha256': loop.sha(spec), 'seal': {'candidate_commit': 'c'}, 'gates': {}}
            folder = root / 'candidates' / '01'
            loop.save_new(folder / 'candidate.json', record)
            loop.save_new(folder / 'candidate-seal.json', {'sha256': loop.sha(folder / 'candidate.json')})
            with patch.object(loop, 'candidate_seal', return_value={'candidate_commit': 'changed'}):
                with self.assertRaisesRegex(ValueError, 'candidate/spec/skills changed'):
                    loop.checked_candidate(root, '01', {'models': {}})
            (folder / 'candidate.json').write_text('{}')
            with self.assertRaisesRegex(ValueError, 'candidate record changed'):
                loop.checked_candidate(root, '01', {})
            with self.assertRaises(ValueError):
                loop.checked_candidate(root, '../01', {})

    def test_interrupted_passed_partial_summary_keeps_primary_and_excludes_success_resources(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            folder = root / 'candidates' / '01' / 'diagnostic' / 'ergo' / 'slab-dt10'
            loop.save_new(folder / 'cohort' / 'summary.json', {'cases': [case('ergo', 'slab-dt10')]})
            record = loop.collect_attempt(folder, 'ergo', 'slab-dt10', interrupted=True)
            self.assertTrue(record['passed'])
            self.assertTrue(record['primary_passed'])
            loop.save_new(folder / 'result.json', record)
            report = loop.status(root)['candidates']['01']['phases']['diagnostic']['ergo']
            self.assertEqual(report['passed'], 0)
            self.assertEqual(report['resources']['duration_s']['sum'], 2)
            self.assertIsNone(report['successful_attempt_resources']['duration_s']['sum'])

    def test_required_suite_uses_selected_candidate_checkout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidate_source = (root / 'candidate-B').resolve()
            selected = {'source_checkout': str(candidate_source), 'command': '/runtime/B/bin/python'}
            private = {'variants': {'revised_plugin': selected},
                       'common': {'host_bin_dirs': [], 'mcp_server': {'env': {}}}}
            with patch.object(loop, 'checked_plan', return_value=({}, [])), patch.object(loop, 'checked_candidate', return_value=({}, private)), patch.object(loop.subprocess, 'call', return_value=0) as call:
                self.assertEqual(loop.worker(root, '02', 'diagnostic'), 0)
            self.assertEqual(call.call_args.kwargs['cwd'], candidate_source)
            self.assertEqual(call.call_args.kwargs['env']['PYTHONPATH'], str(candidate_source / 'src'))
            self.assertEqual(call.call_args.kwargs['env']['AUTOCARP_MCP_CWD'], str(candidate_source))
            self.assertEqual(call.call_args.args[0][0], '/runtime/B/bin/python')

    @unittest.skipUnless(sys.platform == 'linux', 'Case-scoped detached-process cleanup requires Linux /proc')
    def test_outer_timeout_cleans_detached_case_process(self):
        from evaluation.reliability.cleanup import identity
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            cohort = folder / 'cohort'
            cohort.mkdir()
            pidfile = folder / 'detached.pid'
            code = ('import pathlib,subprocess,sys,time; '
                    'child=subprocess.Popen([sys.executable,"-c","import time; time.sleep(30)"],'
                    'cwd=sys.argv[1],start_new_session=True); '
                    'pathlib.Path(sys.argv[2]).write_text(str(child.pid)); time.sleep(30)')
            try:
                with self.assertRaises(TimeoutError):
                    loop.run_process([sys.executable, '-c', code, str(cohort), str(pidfile)], folder / 'worker.log', 1)
                pid = int(pidfile.read_text())
                self.assertIsNotNone(identity(pid), 'Detached child should exercise the scoped-cleanup path')
                receipt = loop.emergency_cleanup(folder)
                self.assertTrue(receipt['passed'])
                self.assertTrue(receipt['case_processes_alive_at_agent_exit'])
                self.assertFalse(receipt['remaining'])
                self.assertIsNone(identity(pid))
                self.assertEqual(len(list(folder.glob('emergency-cleanup-*.json'))), 1)
            finally:
                if pidfile.exists():
                    pid = int(pidfile.read_text())
                    if identity(pid) is not None:
                        os.kill(pid, signal.SIGKILL)


if __name__ == '__main__':
    unittest.main()
