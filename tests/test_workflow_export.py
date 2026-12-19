import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from autocarp.science import ScienceError
from autocarp.workflow_export import export_evidence

class WorkflowExportTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name).resolve()
        def write(name,value):
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(value);return name
        self.write=write
        write('params.json','{"parameters":{"bcl_ms":500}}')
        write('facts.json','{"values":{"peak":38.25,"apd":null,"times":[1,2],"preserved":true}}')
        for p in ('plots/vm.png','plots/vm.csv','original/cell/raw.bin','replay/cell/raw.bin','report/report.pdf','report/spec.json'):write(p,'fixture')
        write('snapshot.json',json.dumps({'files':{'cell/raw.bin':hashlib.sha256(b'fixture').hexdigest()}}))
        c={'id':'cell','execution':'completed','analysis':'completed','replay':'completed','original_preserved':True,'numerical_equality':{'Vm':True},
            'parameter_reference':{'path':'params.json','pointer':'/parameters'},'output_paths':{'raw':'original/cell/raw.bin'},'replay_output_paths':{'raw':'replay/cell/raw.bin'},'primary_plot':{'png':'plots/vm.png','csv':'plots/vm.csv'}}
        self.brief={'components':[c],'measurement_references':{k:{'path':'facts.json','pointer':'/values/'+k,'unit':'1' if k!='peak' else 'mV'} for k in ('peak','apd','times','preserved')},'ambiguous_measurements':[],
            'snapshot_references':[{'root':'original','path':'snapshot.json','pointer':'/files'}],'report_paths':{'pdf':'report/report.pdf','spec':'report/spec.json'}}
    def test_export_preserves_exact_refs_sources_and_template(self):
        before=copy.deepcopy(self.brief);raw=(self.root/'facts.json').read_bytes()
        result=export_evidence(self.root,self.brief,{'output':'completion.json','component_aliases':{'cell':'heart-cell'},'require_replay':True,'require_report':True})
        value=json.loads(Path(result['path']).read_text());self.assertEqual(set(value['components']),{'heart-cell'})
        self.assertEqual(value['measurements'],self.brief['measurement_references']);self.assertEqual(value['report'],self.brief['report_paths'])
        self.assertEqual(self.brief,before);self.assertEqual((self.root/'facts.json').read_bytes(),raw);self.assertEqual(result['scientific_verification'],'not_performed')
        from evaluation.reliability.registry import EvidenceRegistry
        r=EvidenceRegistry(self.root);self.assertIsNone(r.measurement('apd')['value']);self.assertIs(r.measurement('preserved')['value'],True)
        self.assertEqual(r.measurement('times')['value'],[1,2])
    def test_versions_and_explicit_outputs_are_preserved(self):
        a=export_evidence(self.root,self.brief);before=Path(a['path']).read_bytes();b=export_evidence(self.root,self.brief)
        self.assertNotEqual(a['path'],b['path']);self.assertEqual(Path(a['path']).read_bytes(),before)
        with self.assertRaises(ScienceError):export_evidence(self.root,self.brief,{'output':Path(a['path']).name})
    def test_alias_collision_unknown_component_and_multi_primary_fail(self):
        c=copy.deepcopy(self.brief['components'][0]);c['id']='heart';self.brief['components'].append(c)
        for options in ({},{'primary_component':'missing'},{'primary_component':'heart','component_aliases':{'cell':'heart'}},{'primary_component':'heart','component_aliases':{'nope':'x'}}):
            with self.assertRaises(ScienceError):export_evidence(self.root,self.brief,options)
        self.assertFalse(list(self.root.glob('evidence-index*')))
    def test_missing_pointer_and_nonfinite_duplicate_json_fail(self):
        self.brief['measurement_references']['peak']['pointer']='/missing'
        with self.assertRaises(ScienceError):export_evidence(self.root,self.brief)
        self.brief['measurement_references']['peak']['pointer']='/values/peak'
        for raw in ('{"values":{"peak":NaN}}','{"x":1,"x":2}','{"values":{"peak":1e400}}'):
            self.write('facts.json',raw)
            with self.assertRaises(ScienceError):export_evidence(self.root,self.brief)
        self.assertFalse(list(self.root.glob('evidence-index*')))
    def test_output_traversal_symlink_and_original_tree_fail(self):
        (self.root/'alias').symlink_to(self.root/'plots',target_is_directory=True)
        for output in ('../x','/tmp/out.json','a//b.json','original/derived.json','alias/index.json'):
            with self.assertRaises(ScienceError):export_evidence(self.root,self.brief,{'output':output})
        self.assertFalse((self.root/'plots/index.json').exists())
    def test_external_reference_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            external=Path(tmp)/'facts.json';external.write_text('{"x":1}');(self.root/'external.json').symlink_to(external)
            self.brief['measurement_references']['peak']['path']='external.json'
            with self.assertRaises(ScienceError):export_evidence(self.root,self.brief)
    def test_missing_report_incomplete_analysis_and_empty_replay_checks_fail(self):
        self.brief['report_paths']=None
        with self.assertRaises(ScienceError):export_evidence(self.root,self.brief,{'require_report':True})
        self.brief['components'][0]['numerical_equality']={}
        with self.assertRaises(ScienceError):export_evidence(self.root,self.brief,{'require_replay':True})
        self.brief['components'][0]['analysis']='failed'
        with self.assertRaises(ScienceError):export_evidence(self.root,self.brief)
    def test_options_and_measurement_selection_are_explicit(self):
        for options in ({'unknown':1},{'require_report':'false'},{'measurements':['missing']},{'measurements':[]}):
            with self.assertRaises(ScienceError):export_evidence(self.root,self.brief,options)
        self.brief['ambiguous_measurements']=['peak']
        with self.assertRaises(ScienceError):export_evidence(self.root,self.brief,{'measurements':['peak']})
