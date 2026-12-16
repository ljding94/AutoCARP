"""A visualization must not turn missing output into invented simulation frames."""
from pathlib import Path
import struct
import tempfile
import unittest
from evaluation.visuals.prepare import igb_recording


class VisualRecordingTests(unittest.TestCase):
    def fixture(self,values):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        path=Path(folder.name)/'vm.igb'
        header='x:2 y:1 z:1 t:3 type:float systeme:little_endian org_t:2 inc_t:5 dim_t:10 unites_t:ms unites:mV'
        path.write_bytes(header.encode().ljust(1024,b' ')+struct.pack('<'+'f'*len(values),*values))
        return path

    def test_recorded_clock_uses_increment_not_total_dimension(self):
        info=igb_recording(self.fixture([-80,-70,-60,-50,-40,-30]))
        self.assertEqual(info['times_ms'],[2,7,12]);self.assertEqual(info['available_times_ms'],[2,7,12])
        self.assertTrue(info['complete_file'])

    def test_initial_frame_does_not_become_a_complete_animation(self):
        info=igb_recording(self.fixture([-80,-70]))
        self.assertEqual(info['declared_frames'],3);self.assertEqual(info['available_frames'],1)
        self.assertEqual(info['available_times_ms'],[2]);self.assertFalse(info['complete_file'])
        self.assertEqual(info['times_ms'],[2,7,12],'Missing declared times must stay distinguishable from recorded frames')

    def test_partial_frame_bytes_are_never_drawn_as_a_frame(self):
        info=igb_recording(self.fixture([-80,-70,-60]))
        self.assertEqual(info['available_frames'],1);self.assertEqual(info['trailing_partial_frame_bytes'],4)
        self.assertFalse(info['complete_file'])

    def test_partial_first_frame_has_no_recorded_voltage(self):
        info=igb_recording(self.fixture([-80]))
        self.assertEqual(info['available_frames'],0)
        self.assertEqual(info['available_times_ms'],[])
        self.assertEqual(info['trailing_partial_frame_bytes'],4)
        self.assertFalse(info['complete_file'])

    def test_unknown_units_do_not_create_a_mislabeled_voltage_plot(self):
        path=self.fixture([-80,-70]);data=path.read_bytes().replace(b'unites_t:ms',b'unites_t:us');path.write_bytes(data)
        with self.assertRaisesRegex(ValueError,'explicit ms'):igb_recording(path)
