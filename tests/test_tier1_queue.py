from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from evaluation.multimodel import iteration, tier1


class TierOneTests(unittest.TestCase):
    def test_reference(self):
        baseline = dict(model='old', model_sha256='a', runner_sha256='b', trials=3)
        plan = dict(baseline, model='new', model_sha256='c', runner_sha256='d')
        tier1.check_reference(plan, baseline)
        for bad in (dict(plan, trials=2), dict(plan, extra=True), {}):
            with self.assertRaises(ValueError):
                tier1.check_reference(bad, baseline)

    def test_queue_stops_on_unverified_completion(self):
        with TemporaryDirectory() as tmp, patch.object(tier1, 'BASE', Path(tmp)):
            hashes = []
            for key in tier1.MODELS:
                root = tier1.root_for(key)
                (root / 'cohort').mkdir(parents=True)
                iteration.save_new(root / 'plan.json', dict(key=key))
                hashes.append(iteration.sha(root / 'plan.json'))
                iteration.save_new(root / 'cohort/summary.json', {})
                iteration.save_new(root / 'complete.json', dict(plan_sha256=hashes[-1], attempts=108,
                                   summary_sha256=iteration.sha(root / 'cohort/summary.json')))
            with patch.object(iteration, 'run_process', return_value=0) as launch:
                with self.assertRaises(ValueError):
                    tier1.queue(hashes[::-1])
                launch.assert_not_called()
                (tier1.root_for('glimmer') / 'cohort/summary.json').write_text('changed')
                with self.assertRaises(ValueError):
                    tier1.queue(hashes)
                self.assertEqual(launch.call_count, 2)
