import json
from pathlib import Path
import tempfile
import unittest
from evaluation.audits.ca16_evidence import audit, sha


class EvidenceAuditTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.campaign=self.root/'campaign';self.primary=self.campaign/'primary'
        self.case=self.primary/'pi/organ/trial-1/autocarp';self.original=self.case/'workspace/original'
        (self.original/'heart').mkdir(parents=True)
        (self.original/'heart_stdout.log').write_text('read_sv(): Initialization using file: NEVER PUBLISH THIS\n')
        (self.original/'heart/run.stdout').write_text('read_sv(): Initialization using file: ALSO PRIVATE\n')
        (self.original/'heart/vm.igb').write_bytes(b'fixture')
        self.summary=self.primary/'summary.json'
        self.summary.write_text(json.dumps({'cases':[{'case_path':'pi/organ/trial-1/autocarp','arm':'autocarp'}]}))
        (self.case/'verification.json').write_text(json.dumps({'passed':False,'raw':{'state_loaded':False},'checks':{'raw_protocol_arrays':True}}))

    def test_discovers_external_and_stdout_logs_without_changing_scores(self):
        before={str(p):sha(p) for p in self.primary.rglob('*') if p.is_file()}
        output=self.root/'audit.json';result=audit(self.campaign,output)
        self.assertFalse(result['regrading']);self.assertEqual(result['primary_reruns'],0)
        finding=result['findings'][0]
        self.assertEqual({p['path'] for p in finding['candidate_load_logs']},{'heart_stdout.log','heart/run.stdout'})
        self.assertFalse(finding['frozen_passed']);self.assertFalse(finding['frozen_raw_state_loaded'])
        self.assertNotIn('NEVER PUBLISH',output.read_text());self.assertNotIn('ALSO PRIVATE',output.read_text())
        self.assertEqual(before,{str(p):sha(p) for p in self.primary.rglob('*') if p.is_file()})

    def test_refuses_existing_output_and_output_in_primary(self):
        output=self.root/'keep.json';output.write_text('keep')
        for target in (output,self.primary/'audit.json'):
            with self.assertRaises(ValueError):audit(self.campaign,target)
        self.assertEqual(output.read_text(),'keep')

    def test_rejects_case_path_escape(self):
        self.summary.write_text(json.dumps({'cases':[{'case_path':'../escape'}]}))
        with self.assertRaisesRegex(ValueError,'escapes'):audit(self.campaign,self.root/'audit.json')
