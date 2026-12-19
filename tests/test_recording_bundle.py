import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
from autocarp.recording_bundle import recording_bundle
from autocarp.science import ScienceError

class RecordingBundleTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name).resolve()
        self.source=self.root/'inputs/vm.igb';self.source.parent.mkdir();self.raw=b'x:2 y:1 z:1 t:3 type:float systeme:little_endian inc_t:5 org_t:7 unites_t:ms unites:mV'.ljust(1024,b' ')+struct.pack('<6f',-80,-80,20,-20,30,20);self.source.write_bytes(self.raw)
    def plot(self,operation,path,options):
        self.assertEqual(operation,'plot');prefix=Path(options['output_prefix'])
        prefix.with_suffix('.png').write_bytes(b'PNG fixture');prefix.with_suffix('.csv').write_text('t,Vm\n7,-80\n12,20\n17,30\n');return {}
    def test_actual_clock_interpolation_and_external_input_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            real=Path(tmp)/'provided.igb';real.write_bytes(self.raw);self.source.unlink();self.source.symlink_to(real)
            with patch('autocarp.science_api.analyze_output',side_effect=self.plot):r=recording_bundle(self.source,{'workspace':str(self.root),'output':'completion.json'})
            self.assertEqual(r['metrics']['time_start_ms'],7);self.assertEqual(r['metrics']['first_activation_ms'],11);self.assertEqual(r['metrics']['last_activation_ms'],14.5)
            from evaluation.reliability.registry import EvidenceRegistry
            reg=EvidenceRegistry(self.root,[real]);self.assertEqual(reg.file(reg.data['components']['recording']['outputs']['vm_igb'],allow_inputs=True),real.resolve())
            self.assertEqual(real.read_bytes(),self.raw);self.assertIsNone(r['index'].get('independent_verification'))
    def test_versions_preserve_previous_bundle(self):
        with patch('autocarp.science_api.analyze_output',side_effect=self.plot):
            a=recording_bundle(self.source,{'workspace':str(self.root)});raw=Path(a['index']['path']).read_bytes();b=recording_bundle(self.source,{'workspace':str(self.root)})
        self.assertNotEqual(a['directory'],b['directory']);self.assertEqual(Path(a['index']['path']).read_bytes(),raw)
    def test_unsafe_paths_fail_before_any_analysis(self):
        (self.root/'derived-alias').symlink_to(self.root/'inputs',target_is_directory=True)
        with patch('autocarp.recording_bundle.field_summary') as summary:
            for opts in ({'output_dir':'../x'},{'output':'/tmp/index.json'},{'output_dir':'inputs/derived'},{'output_dir':'derived-alias/new'},{'node':True}):
                with self.assertRaises(ScienceError):recording_bundle(self.source,{'workspace':str(self.root),**opts})
            summary.assert_not_called()
    def test_failed_plot_keeps_partial_evidence_without_index(self):
        with patch('autocarp.science_api.analyze_output',side_effect=ScienceError('plot fixture failure')):
            with self.assertRaises(ScienceError):recording_bundle(self.source,{'workspace':str(self.root),'output':'completion.json'})
        self.assertFalse((self.root/'completion.json').exists());self.assertTrue((self.root/'analysis/recording/v001/failure.json').is_file())
    def test_changed_recording_rejected_after_plot(self):
        def change(*args):
            self.plot(*args);self.source.write_bytes(self.raw+b'x')
        with patch('autocarp.science_api.analyze_output',side_effect=change):
            with self.assertRaises(ScienceError):recording_bundle(self.source,{'workspace':str(self.root),'output':'completion.json'})
        self.assertFalse((self.root/'completion.json').exists())
    def test_missing_metrics_not_invented(self):
        with patch('autocarp.recording_bundle.field_summary',return_value={'nodes':2}):
            with self.assertRaises(ScienceError):recording_bundle(self.source,{'workspace':str(self.root)})
        self.assertFalse(list(self.root.glob('evidence-index*')))
