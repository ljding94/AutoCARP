import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from evaluation.multimodel import mistral_queue as q
from evaluation.multimodel.run import schedule


class QueueTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / 'control_center/stages/ca-19/fleet-full/plan.json'
        self.old = q.load(path)
        self.assertEqual(q.sha(path), q.FROZEN)
        self.new = dict(self.old, model=q.MODEL, model_sha256=q.FILES['models.json'],
                        runner_sha256=q.FILES['full_fleet.py'])
        self.receipt = dict(attempts=108, summary_sha256='test', plan_sha256=q.FROZEN)
        tasks = [dict(id=k) for k in self.old['task_seconds']]
        self.rows = [dict(task_id=t['id'], trial=i, arm=a, model=self.old['model'],
                          passed=False, checks=dict(inputs_unchanged=True, valid_timing=True),
                          execution_integrity=dict(cleanup_passed=True))
                     for t, i, a in schedule(tasks, 3, tuple(self.old['arms']))]

    def test_complete_regardless_of_scores(self):
        q.check_baseline(self.old, self.receipt, self.rows, 'test')
        q.compare_plans(self.old, self.new)
        self.assertEqual(q.sha(Path(q.__file__).with_name('full_fleet.py')), q.FILES['full_fleet.py'])

    def test_incomplete_tampered_or_duplicate(self):
        for rows in (self.rows[:-1], self.rows[::-1], self.rows[:-1] + self.rows[:1]):
            with self.assertRaises(ValueError):
                q.check_baseline(self.old, self.receipt, rows, 'test')
        with self.assertRaises(ValueError):
            q.check_baseline(self.old, self.receipt, self.rows, 'other')
        self.rows[0]['execution_integrity']['cleanup_passed'] = False
        with self.assertRaises(ValueError):
            q.check_baseline(self.old, self.receipt, self.rows, 'test')

    def test_no_budget_product_or_model_substitution(self):
        for key in ('tools', 'candidate_commit', 'model', 'model_sha256', 'schedule_sha256'):
            with self.assertRaises(ValueError):
                q.compare_plans(self.old, dict(self.new, **{key:'other'}))

    def test_stopped_predecessor_blocks_probe(self):
        with patch.object(q, 'wait_for_baseline', side_effect=ValueError), patch.object(q, 'probe') as probe:
            with self.assertRaises(ValueError):
                q.launch()
            probe.assert_not_called()

    def test_same_panel_dispatch_only_after_checks(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            new = root / 'new'
            def freeze(*args, **kwargs):
                new.mkdir()
                (new / 'plan.json').write_text(json.dumps(self.new))
                return q.sha(new / 'plan.json')
            (root / 'plan.json').write_text(json.dumps(self.old))
            (root / 'selection.json').write_text('{"endpoint":"local","id":"test"}')
            (root / 'ca19-benchmark-config').mkdir()
            spec = root / 'ca19-benchmark-config/swarm-spec.3.json'
            spec.write_text('{"common":{}}')
            self.old['spec_sha256'] = self.new['spec_sha256'] = q.sha(spec)
            (root / 'plan.json').write_text(json.dumps(self.old))
            with patch.multiple(q, NEW=new, OLD=root, HERE=root, QUEUE=root, RUNS=root), \
                 patch.object(q, 'wait_for_baseline'), patch.object(q, 'guard'), \
                 patch('evaluation.multimodel.models.check_model'), \
                 patch.object(q.subprocess, 'check_output', side_effect=freeze), \
                 patch.object(q, 'probe') as probe, patch.object(q, 'diagnostics', return_value=True), \
                 patch.object(q.subprocess, 'run') as submit:
                q.launch()
                probe.assert_called_once()
                submit.assert_called_once()
                self.assertEqual(submit.call_args.args[0][-2:], ['--run', q.sha(new/'plan.json')])
                self.assertEqual(q.load(root/'status.json')['state'], 'submitted')
