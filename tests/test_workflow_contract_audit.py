import json
import os
from pathlib import Path
import tempfile
import unittest
try:
    from evaluation.workflows.audit import discover_snapshot,discover_measurements,corroborate_peak
    from evaluation.expanded.verify import hashes
except ImportError:
    discover_snapshot=None


@unittest.skipUnless(discover_snapshot,'contract audit needs optional NumPy')
class WorkflowContractAuditTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        (self.root/'original').mkdir();(self.root/'original/vm.igb').write_bytes(b'fixture field')
        (self.root/'client-chosen-name.json').write_text(json.dumps(hashes(self.root/'original')))
        self.numeric=self.root/'replayed.igb';self.numeric.write_bytes(b'replay field')
        os.utime(self.root/'client-chosen-name.json',ns=(1000000000,1000000000));os.utime(self.numeric,ns=(2000000000,2000000000))
        (self.root/'metrics.json').write_text('{"cable":{"achieved_speed_m_per_s":0.52}}')
        self.spec={'artifacts':[{'id':'m','path':'metrics.json'}],'claims':[{'label':'Achieved cable speed','value':.52,'unit':'m/s','source_id':'m','pointer':'/cable/achieved_speed_m_per_s'}]}

    def test_valid_snapshot_is_discovered_without_a_mandated_filename(self):
        result=discover_snapshot(self.root,[self.numeric]);self.assertTrue(result['satisfied'])
        self.assertEqual(result['candidates'][0]['path'],'client-chosen-name.json')

    def test_original_change_or_late_snapshot_is_rejected(self):
        os.utime(self.root/'client-chosen-name.json',ns=(3000000000,3000000000))
        self.assertFalse(discover_snapshot(self.root,[self.numeric])['satisfied'])
        os.utime(self.root/'client-chosen-name.json',ns=(1000000000,1000000000));(self.root/'original/vm.igb').write_bytes(b'changed')
        self.assertFalse(discover_snapshot(self.root,[self.numeric])['satisfied'])

    def test_same_quantity_with_a_different_bound_json_pointer_is_accepted(self):
        before=(self.root/'metrics.json').read_bytes()
        result=discover_measurements(self.root,self.spec,{'speed_m_per_s':.52})
        self.assertTrue(result['satisfied']);self.assertEqual(before,(self.root/'metrics.json').read_bytes())

    def test_narrative_corroboration_does_not_invent_a_claim_binding(self):
        (self.root/'cell.json').write_text('{"last_beat":{"peak":-58.6}}')
        spec={'summary':'The last cell peak was -58.6 mV.','artifacts':[{'id':'cell','path':'cell.json','role':'measurement'}],'claims':[]}
        self.assertTrue(corroborate_peak(self.root,spec,-58.6)['corroborated'])
        self.assertFalse(discover_measurements(self.root,spec,{'peak':-58.6})['satisfied'])

    def test_wrong_value_and_wrong_unit_remain_failures(self):
        self.spec['claims'][0]['value']=.6
        self.assertFalse(discover_measurements(self.root,self.spec,{'speed_m_per_s':.52})['satisfied'])
        self.spec['claims'][0].update(value=.52,unit='ms')
        self.assertFalse(discover_measurements(self.root,self.spec,{'speed_m_per_s':.52})['satisfied'])
