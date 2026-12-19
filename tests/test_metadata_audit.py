import json
from pathlib import Path
import tempfile
import unittest
from evaluation.reliability.audit_metadata import allow_extra_metadata
from evaluation.reliability.registry import EvidenceRegistry,ContractError

class MetadataRuleAuditTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name).resolve();(self.root/'source.json').write_text('{"x":1}')
        self.data={'schema_version':1,'status':'complete','components':{},'measurements':{'x':{'path':'source.json','pointer':'/x','unit':'1'}},'plot':{'png':'p.png','csv':'p.csv'},'extra_annotation':'optional notes'}
        self.save()
    def save(self):(self.root/'completion.json').write_text(json.dumps(self.data))
    def test_extra_metadata_only_and_frozen_policy_restored(self):
        before=(self.root/'completion.json').read_bytes()
        with self.assertRaises(ContractError):EvidenceRegistry(self.root)
        with allow_extra_metadata() as ignored:
            self.assertEqual(EvidenceRegistry(self.root).measurement('x')['value'],1)
            self.assertEqual(ignored,[{'where':'registry','keys':['extra_annotation']}])
        with self.assertRaises(ContractError):EvidenceRegistry(self.root)
        self.assertEqual(before,(self.root/'completion.json').read_bytes())
    def test_required_fields_and_types_stay_required(self):
        self.data['measurements']['x'].pop('unit');self.save()
        with allow_extra_metadata(),self.assertRaises(ContractError):EvidenceRegistry(self.root)
        self.data['measurements']['x']['unit']='1';self.data['schema_version']=True;self.save()
        with allow_extra_metadata(),self.assertRaises(ContractError):EvidenceRegistry(self.root)
    def test_external_paths_and_bad_pointers_remain_rejected(self):
        self.data['measurements']['x']['path']='../outside.json';self.save()
        with allow_extra_metadata(),self.assertRaises(ContractError):EvidenceRegistry(self.root)
        self.data['measurements']['x']['path']='source.json';self.data['measurements']['x']['pointer']='/missing';self.save()
        with allow_extra_metadata():
            reg=EvidenceRegistry(self.root)
            with self.assertRaises(ContractError):reg.measurement('x')
    def test_nonfinite_and_duplicate_sources_rejected(self):
        for raw in ('{"x":NaN}','{"x":1,"x":2}'):
            (self.root/'source.json').write_text(raw)
            with allow_extra_metadata():
                reg=EvidenceRegistry(self.root)
                with self.assertRaises(ContractError):reg.measurement('x')
