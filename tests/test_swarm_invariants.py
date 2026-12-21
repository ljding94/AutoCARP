"""Small regressions from CA-19's closed original-task diagnosis."""
from pathlib import Path
import struct
import tempfile
import unittest

from autocarp.science import ScienceError, cell_metrics
from autocarp.workflow_storage import hashes, write_json
from autocarp.workflows import _check, _plan_digest


class ScientificHandoffInvariants(unittest.TestCase):
    def test_aligned_first_cycle_counts_even_when_last_metrics_are_unchanged(self):
        # Four complete windows, plus the final endpoint. Dropping the first
        # window leaves the final peak and peak difference plausible but wrong count.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            times = list(range(401))
            values = []
            for time in times:
                cycle, phase = divmod(time, 100)
                peak = 35 + cycle
                if phase <= 5:
                    value = -80
                elif phase <= 10:
                    value = -80 + (peak + 80) * (phase - 5) / 5
                elif phase <= 85:
                    value = peak - (peak + 80) * (phase - 10) / 75
                else:
                    value = -80
                values.append(value)
            for name, data in (('t', times), ('Vm', values)):
                (root / ('model.' + name + '.bin')).write_bytes(struct.pack('<401d', *data))
            header = root / 'model_header.txt'
            header.write_text('0 # little endian\nmodel.t.bin Real 8 401\nmodel.Vm.bin Real 8 401\n')
            result = cell_metrics(header, 100)
            self.assertEqual([beat['start_ms'] for beat in result['beats']], [0, 100, 200, 300])
            self.assertEqual([beat['peak'] for beat in result['beats']], [35, 36, 37, 38])
            self.assertEqual(result['last_beat']['peak'], 38)
            self.assertEqual(result['last_two_peak_difference'], 1)

    def test_late_component_additions_invalidate_full_original_snapshot(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pacing = root / 'original/pacing/raw.bin'
            pacing.parent.mkdir(parents=True)
            pacing.write_bytes(b'unchanged original simulation')
            workflow = {'components': []}
            workflow['plan_sha256'] = _plan_digest(workflow)
            snapshot = root / 'snapshot.json'
            write_json(snapshot, hashes(root / 'original'))
            saved = snapshot.read_bytes()
            _check(root, workflow)
            restitution = root / 'original/restitution/new-result.dat'
            restitution.parent.mkdir()
            restitution.write_bytes(b'new component after replay checkpoint')
            with self.assertRaisesRegex(ScienceError, 'differs from the pre-replay snapshot'):
                _check(root, workflow)
            self.assertEqual(snapshot.read_bytes(), saved)
            self.assertEqual(pacing.read_bytes(), b'unchanged original simulation')
            self.assertTrue(restitution.is_file())
