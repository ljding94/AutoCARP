"""Synthetic split-run evidence for the CA-19 audit only."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from evaluation.multimodel import audit_spark_continuation as audit


class SparkAuditTest(unittest.TestCase):
    def setUp(self):
        first, second = [Path(f'ca19-tier1-spark-nemotron.{i}') for i in (1, 2)]
        files = {}
        self.files = files
        mock = patch.object(audit, 'read', side_effect=lambda path: files[path])
        mock.start()
        self.addCleanup(mock.stop)
        exists = patch.object(Path, 'exists', autospec=True, return_value=True)
        exists.start()
        self.addCleanup(exists.stop)
        glob = patch.object(Path, 'rglob', return_value=[])
        glob.start()
        self.addCleanup(glob.stop)

        def save(path, value):
            files[path] = json.dumps(value).encode()

        save(Path('ca19-tier1-spark-job.2/status.json'), dict(state='done', exit_code=0))
        save(Path('ca19-tier1-spark-payload.1/continue_spark.py'), 'fixture')
        save(second/'cohort/run-status.json', dict(state='complete'))
        arms = ['native', 'revised_plugin']
        tasks = [str(i) for i in range(18)]
        keys = [(t, n, a) for n in (1, 2, 3) for t in tasks for a in arms]
        save(first/'plan.json', dict(model='fixture', schedule_sha256=audit.digest(keys),
                                     task_sha256=tasks, arms=arms))
        for root, slots in ((first, keys[:36]), (second, keys[36:])):
            rows = []
            for t, n, a in slots:
                path = f'{t}/{n}/{a}'
                folder = root/'cohort'/path
                save(folder/'events.jsonl', 'event')
                row = dict(model='fixture', task_id=t, trial=n, arm=a, case_path=path,
                           events_sha256=audit.sha(folder/'events.jsonl'), passed=a == arms[1],
                           plugin_adoption=False, termination={'stop_reason': 'time_limit'},
                           duration_s=1, tool_calls=3, usage={}, usage_coverage=dict(
                               complete=False, started_model_messages=1, complete_usage_messages=0))
                rows.append(row)
                save(folder/'verification.json', row)
                save(folder/'cleanup.json', dict(passed=True, remaining=[]))
            save(root/'cohort/summary.json', dict(cases=rows))
        prefix = audit.sha(first/'cohort/summary.json')
        meta = dict(prefix_sha256=prefix, remaining_schedule_sha256=audit.digest(keys[36:]),
                    runner_sha256=audit.sha(Path('ca19-tier1-spark-payload.1/continue_spark.py')))
        save(second/'plan.json', meta)
        save(second/'started.json', meta)
        for name, root in [('FIRST', first), ('SECOND', second)]:
            seal = patch.object(audit, name, audit.sha(root/'plan.json'))
            seal.start()
            self.addCleanup(seal.stop)
        save(second/'complete.json', dict(prefix_sha256=prefix, plan_sha256=audit.SECOND,
                                          summary_sha256=audit.sha(second/'cohort/summary.json'), attempts=108))
        self.second = second

    def test_complete(self):
        result = audit.audit()
        self.assertEqual(result['pairs'], {'revised_plugin': 54})
        self.assertEqual(result['arms']['native']['timeouts'], 54)
        self.assertEqual(result['arms']['native']['complete_usage_cases'], 0)

    def test_changed_event(self):
        self.files[self.second/'cohort/0/2/native/events.jsonl'] = b'changed'
        with self.assertRaises(ValueError):
            audit.audit()

    def test_duplicate_even_with_new_receipt(self):
        path = self.second/'cohort/summary.json'
        data = audit.load(path)
        data['cases'][1] = data['cases'][0]
        self.files[path] = json.dumps(data).encode()
        receipt = self.second/'complete.json'
        self.files[receipt] = json.dumps(dict(audit.load(receipt), summary_sha256=audit.sha(path))).encode()
        with self.assertRaisesRegex(ValueError, 'schedule'):
            audit.audit()
