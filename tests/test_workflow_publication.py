import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
try:
    from evaluation.workflows.publish import publish
except ImportError:
    publish=None


@unittest.skipUnless(publish and importlib.util.find_spec('reportlab'),'workflow publication needs optional pypdf and reportlab')
class WorkflowPublicationTests(unittest.TestCase):
    def setUp(self):
        from reportlab.pdfgen.canvas import Canvas
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name);self.campaign=self.root/'campaign';self.campaign.mkdir();cases=[]
        for kind in ('tissue','organ'):
            for version in ('old','new'):
                record={'task':kind,'version':version,'passed':version=='new','duration_s':12,'tool_calls':8,'checks':{'fixture':version=='new'},'details':{}}
                cases.append(record);folder=self.campaign/kind/version;report=folder/'workspace/report';(report/'assets').mkdir(parents=True)
                (folder/'verification.json').write_text(json.dumps(record))
                asset=report/'assets/figure.png';asset.write_bytes(b'fixture asset')
                (report/'report.html').write_text('<html><p>Fixture</p><img src="assets/figure.png"></html>')
                (report/'report.json').write_text('{}')
                (report/'provenance.json').write_text(json.dumps({'artifacts':[{'copied_path':'assets/figure.png','sha256':hashlib.sha256(asset.read_bytes()).hexdigest()}]}))
                c=Canvas(str(report/'report.pdf'));c.drawString(20,20,'Fixture only');c.save()
        (self.campaign/'summary.json').write_text(json.dumps({'cases':cases}))
        (self.campaign/'protocol.json').write_text('{}')
        (self.campaign/'status.json').write_text(json.dumps({'state':'completed','completed':4}))

    def test_preserves_all_frozen_verdicts_and_source_bytes(self):
        before={str(p):p.read_bytes() for p in self.campaign.rglob('*') if p.is_file()}
        out=self.root/'public';result=publish(self.campaign,out)
        self.assertEqual([c['passed'] for c in result['records']],[False,True,False,True])
        self.assertTrue(result['sources_unchanged']);self.assertFalse(result['regrading']);self.assertEqual(result['reruns'],0)
        self.assertEqual(before,{str(p):p.read_bytes() for p in self.campaign.rglob('*') if p.is_file()})
        self.assertTrue((out/'index.html').is_file())

    def test_audit_annotation_does_not_replace_frozen_verdicts(self):
        source=self.campaign/'summary.json'
        records=[{'task':c['task'],'version':c['version'],'frozen_passed':c['passed'],'audited_task_contract_satisfied':True} for c in json.loads(source.read_text())['cases']]
        audit_file=self.root/'audit.json';audit_file.write_text(json.dumps({'summary_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'sources_unchanged':True,'posthoc':True,'records':records}))
        result=publish(self.campaign,self.root/'public',audit_file)
        self.assertEqual([c['passed'] for c in result['records']],[False,True,False,True])
        self.assertTrue(all(c['posthoc_contract_satisfied'] for c in result['records']))
        self.assertTrue((self.root/'public/evidence-audit.json').is_file())
        self.assertIn('Do not present the frozen pass/fail difference',(self.root/'public/index.html').read_text())

    def test_refuses_bound_asset_mismatch_before_publication(self):
        (self.campaign/'tissue/old/workspace/report/assets/figure.png').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'hash mismatch'):publish(self.campaign,self.root/'public')
        self.assertFalse((self.root/'public').exists())

    def test_refuses_active_html_before_publication(self):
        (self.campaign/'tissue/old/workspace/report/report.html').write_text('<script>alert(1)</script>')
        with self.assertRaisesRegex(ValueError,'Active'):publish(self.campaign,self.root/'public')
        self.assertFalse((self.root/'public').exists())

    def test_refuses_incomplete_campaign(self):
        (self.campaign/'status.json').write_text('{"state":"running","completed":3}')
        with self.assertRaisesRegex(ValueError,'four attempts'):publish(self.campaign,self.root/'public')
        self.assertFalse((self.root/'public').exists())
