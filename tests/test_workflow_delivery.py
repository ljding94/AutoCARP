import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from autocarp.science import ScienceError, fingerprint
from autocarp.workflow_delivery import deliver_evidence


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'evidence').mkdir()
        (self.root / 'report').mkdir()
        self.values = {'nested': {'a/b': [1, True, None, 'x'], 'tilde~key': {'': 2.5}}, 'obj': {'x': 1}}
        self.write('evidence/values.json', self.values)
        self.write_bytes('evidence/plot.png', b'\x89PNG\r\n\x1a\nexact\x00bytes')
        self.write_bytes('evidence/plot.csv', b'x,y\r\n0,1\r\n')
        self.write_bytes('report/report.pdf', b'%PDF-1.4\nexact\x00pdf')
        self.write_bytes('report/report.spec', b'{"claims":["narrative"],"path":"evidence/values.json"}')
        self.write_bytes('report/report.html', b'<b>report</b>')
        self.write_bytes('report/assets/fig one.png', b'asset\x00bytes')
        self.write_bytes('report/ignored.log', b'not delivered')
        self.index = {
            'schema_version': 1, 'status': 'complete', 'components': {'main': {}},
            'measurements': {
                'array': {'path': 'evidence/values.json', 'pointer': '/nested/a~1b', 'unit': 'mV'},
                'boolean': {'path': 'evidence/values.json', 'pointer': '/nested/a~1b/1', 'unit': '1'},
                'nothing': {'path': 'evidence/values.json', 'pointer': '/nested/a~1b/2', 'unit': '1'},
                'escaped': {'path': 'evidence/values.json', 'pointer': '/nested/tilde~0key/', 'unit': 'V'},
            },
            'plot': {'png': 'evidence/plot.png', 'csv': 'evidence/plot.csv'},
            'report': {'pdf': 'report/report.pdf', 'spec': 'report/report.spec', 'html': 'report/report.html'},
        }
        self.write('evidence/index.json', self.index)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding='utf-8')

    def write_bytes(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)

    def test_exact_answers_and_byte_copies_preserve_sources(self):
        before = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        result = deliver_evidence(str(self.root), 'evidence/index.json', {
            'answers': 'answers.json', 'plot_png': 'plot.png', 'plot_csv': 'plot.csv',
            'report_directory': 'bundle', 'report_spec': 'standalone.spec',
        })
        self.assertEqual(result['status'], 'delivered')
        answer = json.loads((self.root / 'answers.json').read_text())
        self.assertEqual(answer, {'array': [1, True, None, 'x'], 'boolean': True, 'nothing': None, 'escaped': 2.5})
        self.assertEqual(list(answer), ['array', 'boolean', 'nothing', 'escaped'])
        self.assertEqual((self.root / 'plot.png').read_bytes(), b'\x89PNG\r\n\x1a\nexact\x00bytes')
        self.assertEqual((self.root / 'plot.csv').read_bytes(), b'x,y\r\n0,1\r\n')
        self.assertEqual((self.root / 'bundle/report.pdf').read_bytes(), b'%PDF-1.4\nexact\x00pdf')
        self.assertEqual((self.root / 'bundle/report.spec').read_bytes(), b'{"claims":["narrative"],"path":"evidence/values.json"}')
        self.assertEqual((self.root / 'bundle/assets/fig one.png').read_bytes(), b'asset\x00bytes')
        self.assertFalse((self.root / 'bundle/ignored.log').exists())
        self.assertEqual((self.root / 'standalone.spec').read_bytes(), b'{"claims":["narrative"],"path":"evidence/values.json"}')
        for name, raw in before.items():
            self.assertEqual((self.root / name).read_bytes(), raw)
        receipt = json.loads((self.root / 'delivery-001.json').read_text())
        self.assertEqual(receipt['status'], 'delivered')
        self.assertEqual(receipt['scientific_verification'], 'not_performed')
        self.assertEqual(receipt['measurements']['escaped']['source']['pointer'], '/nested/tilde~0key/')
        self.assertEqual(receipt['source_index']['sha256'], fingerprint(self.root / 'evidence/index.json')['sha256'])
        self.assertEqual(receipt['source_index']['path'], 'evidence/index.json')
        for entry in receipt['sources']:
            self.assertFalse(Path(entry['path']).is_absolute())
            self.assertTrue((self.root / entry['path']).is_file())
        for item in receipt['delivered']:
            self.assertFalse(Path(item['path']).is_absolute())
            self.assertTrue((self.root / item['path']).exists())

    def test_default_receipts_use_fresh_versions(self):
        first = deliver_evidence(str(self.root), 'evidence/index.json', {'answers': 'one.json'})
        second = deliver_evidence(str(self.root), 'evidence/index.json', {'answers': 'two.json'})
        self.assertEqual(first['receipt'], 'delivery-001.json')
        self.assertEqual(second['receipt'], 'delivery-002.json')
        self.assertTrue((self.root / 'delivery-001.json').is_file())
        self.assertTrue((self.root / 'delivery-002.json').is_file())
        self.assertTrue((self.root / 'one.json').is_file())
        self.assertTrue((self.root / 'two.json').is_file())

    def test_missing_report_and_invalid_refs_leave_no_outputs(self):
        del self.index['report']
        self.write('evidence/index.json', self.index)
        with self.assertRaisesRegex(ScienceError, 'manage_workflow'):
            deliver_evidence(str(self.root), 'evidence/index.json', {'report_spec': 'out.spec'})
        self.assertFalse((self.root / 'out.spec').exists())
        self.index['measurements']['bad'] = {'path': 'evidence/values.json', 'pointer': '/obj', 'unit': '1'}
        self.write('evidence/index.json', self.index)
        with self.assertRaises(ScienceError):
            deliver_evidence(str(self.root), 'evidence/index.json', {'answers': 'answers.json', 'measurements': ['bad']})
        self.assertFalse((self.root / 'answers.json').exists())
        self.assertFalse((self.root / 'delivery-001.json').exists())

    def test_existing_symlink_escape_and_overlap_reject_before_writes(self):
        (self.root / 'existing').write_text('keep')
        cases = [
            {'answers': 'existing'},
            {'answers': '../escape.json'},
            {'answers': 'same', 'plot_csv': 'same'},
            {'answers': 'folder/answers', 'report_directory': 'folder'},
            {'answers': 'original/answers'},
            {'measurements': ['array']},
            {'answers': 'a.json', 'measurements': [['unhashable']]},
        ]
        for options in cases:
            with self.assertRaises(ScienceError):
                deliver_evidence(str(self.root), 'evidence/index.json', options)
            self.assertFalse((self.root / 'same').exists())
            self.assertFalse((self.root / 'folder').exists())
            self.assertFalse((self.root / 'a.json').exists())
        (self.root / 'linked').symlink_to(self.root / 'evidence', target_is_directory=True)
        with self.assertRaises(ScienceError):
            deliver_evidence(str(self.root), 'evidence/index.json', {'plot_png': 'linked/new.png'})
        self.assertFalse((self.root / 'linked/new.png').exists())
        self.assertEqual((self.root / 'existing').read_text(), 'keep')

    def test_destination_inside_source_report_bundle_rejects(self):
        with self.assertRaises(ScienceError):
            deliver_evidence(str(self.root), 'evidence/index.json', {'report_directory': 'report/new-folder'})
        self.assertFalse((self.root / 'report/new-folder').exists())
        self.assertFalse((self.root / 'delivery-001.json').exists())
        self.assertTrue((self.root / 'report/report.pdf').is_file())

    def test_partial_io_failure_publishes_no_success_receipt(self):
        with mock.patch('autocarp.workflow_delivery._copy', side_effect=[None, OSError('disk full')]):
            with self.assertRaises(OSError):
                deliver_evidence(str(self.root), 'evidence/index.json', {
                    'plot_png': 'one.png', 'plot_csv': 'two.csv', 'receipt': 'receipt.json'})
        self.assertFalse((self.root / 'receipt.json').exists())
        self.assertFalse((self.root / 'delivery-001.json').exists())
        self.assertFalse((self.root / 'two.csv').exists())

    def test_source_mutation_during_copy_publishes_no_success_receipt(self):
        source = self.root / 'evidence/plot.csv'
        original = source.read_bytes()
        from autocarp.workflow_delivery import _copy
        def mutate(src, dst):
            _copy(src,dst)
            self.write('evidence/values.json', {'changed': True})
        with mock.patch('autocarp.workflow_delivery._copy', side_effect=mutate):
            with self.assertRaises(ScienceError):
                deliver_evidence(str(self.root), 'evidence/index.json', {
                    'plot_png': 'one.png', 'plot_csv': 'two.csv', 'receipt': 'receipt.json'})
        self.assertFalse((self.root / 'receipt.json').exists())
        self.assertEqual((self.root / 'two.csv').read_bytes(), original)


    def test_pending_report_does_not_claim_delivery_or_create_index(self):
        from autocarp.workflow_finish import finish_delivery
        facts={'components':[{'execution':'completed','analysis':'completed','replay':'completed'}],
               'report_paths':None,'narrative_path':str(self.root/'narrative.json'),
               'narrative_template':{'summary':'','methods':[],'results':[],'limitations':[],'conclusions':[]}}
        before={str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        with mock.patch('autocarp.workflow_finish.brief',return_value=facts),mock.patch('autocarp.workflow_finish.export_evidence') as export:
            value=finish_delivery(self.root,{}, {'report_directory':'published'})
        self.assertEqual(value['state'],'awaiting_narrative');export.assert_not_called()
        self.assertEqual(before,{str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_completed_delivery_reuses_files_and_rejects_changed_copy(self):
        from autocarp.workflow_finish import finish_delivery
        facts={'components':[{'execution':'completed','analysis':'completed','replay':'completed'}],'report_paths':None}
        with mock.patch('autocarp.workflow_finish.brief',return_value=facts),mock.patch('autocarp.workflow_finish.export_evidence',return_value={'path':str(self.root/'evidence/index.json')}) as export:
            first=finish_delivery(self.root,{}, {'answers':'published.json'})
            before={str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
            self.assertEqual(finish_delivery(self.root,{}, {'answers':'published.json'}),first)
            self.assertEqual(before,{str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()});export.assert_called_once()
            facts['report_paths']={'pdf':'new-report.pdf'}
            with self.assertRaisesRegex(ScienceError,'evidence changed'):finish_delivery(self.root,{}, {'answers':'published.json'})
            facts['report_paths']=None
            (self.root/'published.json').write_text('{}')
            with self.assertRaisesRegex(ScienceError,'changed'):finish_delivery(self.root,{}, {'answers':'published.json'})

    def test_source_limit_and_index_read_mutation_precede_outputs(self):
        from autocarp.workflow_delivery import load_json
        with mock.patch('autocarp.workflow_delivery._LIMIT',1):
            with self.assertRaises(ScienceError):deliver_evidence(str(self.root),'evidence/index.json',{'answers':'published.json'})
        self.assertFalse((self.root/'published.json').exists())
        def change(path):
            value=load_json(path)
            if path.name=='index.json':path.write_text('{}')
            return value
        with mock.patch('autocarp.workflow_delivery.load_json',side_effect=change):
            with self.assertRaisesRegex(ScienceError,'changed'):deliver_evidence(str(self.root),'evidence/index.json',{'answers':'published.json'})
        self.assertFalse((self.root/'published.json').exists())


if __name__ == '__main__':
    unittest.main()
