import json
from pathlib import Path
import struct
import tempfile
import unittest
from autocarp.science import ScienceError,bench_field_fingerprints,cell_summary,cv_summary,field_summary
from autocarp.workflow_facts import analysis_summary


class WorkflowFactTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name).resolve()

    def bench(self):
        fields={'t':[0,1,2,3,4,5,6,7,8],'Vm':[-80,20,30,-70,-80,20,25,-70,-80],'Cai':[.1,.2,.4,.2,.1,.2,.3,.2,.1],'gate':[0]*9}
        header=self.root/'tenTusscherPanfilov_header.txt';lines=['0']
        for key,values in fields.items():
            name='cell.'+key+'.bin';(self.root/name).write_bytes(struct.pack('<'+str(len(values))+'d',*values));lines.append(f'{name} Real 8 {len(values)}')
        header.write_text('\n'.join(lines)+'\n');return header

    def test_cell_summary_preserves_calcium_and_complete_window_values(self):
        value=cell_summary(self.bench(),4)
        self.assertEqual(value['complete_beats'],2);self.assertEqual(value['last_peak_vm_mv'],25)
        self.assertEqual(value['last_peak_cai_um'],.3);self.assertEqual(value['last_minimum_cai_um'],.1)
        self.assertTrue(value['calcium_available']);self.assertEqual(value['units']['last_peak_cai_um'],'uM')
        self.assertNotIn('beats',value);self.assertEqual(len(value['field_sources']),3)

    def test_exact_replay_fingerprints_include_non_vm_fields(self):
        header=self.bench();before=bench_field_fingerprints(header)
        path=self.root/'cell.gate.bin';values=[0]*9;values[3]=1;path.write_bytes(struct.pack('<9d',*values));after=bench_field_fingerprints(header)
        self.assertEqual(before['Vm']['sha256'],after['Vm']['sha256']);self.assertNotEqual(before['gate']['sha256'],after['gate']['sha256'])

    def test_field_summary_interpolates_instead_of_snapping_to_frame(self):
        path=self.root/'vm.igb';path.write_bytes(b'x:2 y:1 z:1 t:3 type:float systeme:little_endian inc_t:5 org_t:0 unites_t:ms unites:mV'.ljust(1024,b' ')+struct.pack('<6f',-80,-80,20,-20,30,20))
        value=field_summary(path);self.assertEqual(value['first_activation_ms'],4);self.assertEqual(value['last_activation_ms'],7.5)
        self.assertEqual(value['time_end_ms'],10);self.assertNotIn('activation_ms',value)

    def test_cv_tolerance_can_use_full_precision_and_rejects_unrelated_details(self):
        path=self.root/'results.dat';path.write_text('.5202 .1 .2 .0667\n')
        (self.root/'tune.json').write_text('{"results":{"vel":0.520249}}')
        value=cv_summary(path);self.assertEqual(value['speed_m_per_s'],.5202);self.assertEqual(value['full_precision_speed_m_per_s'],.520249)
        self.assertGreater(abs(value['full_precision_speed_m_per_s']-.52),.0002)
        (self.root/'tune.json').write_text('{"results":{"vel":0.6}}')
        with self.assertRaises(ScienceError):cv_summary(path)

    def test_restitution_facts_use_only_captured_rows_and_preceding_di(self):
        directory=self.root/'analysis';directory.mkdir();(directory/'restitution.json').write_text(json.dumps({'rows':[{'prematurity':'*','di_ms':1,'apd90_ms':2},{'prematurity':'P','di_ms':210,'following_di_ms':999,'apd90_ms':280}]}))
        item={'id':'s2','study_id':'apd-restitution','parameters':{},'attempts':[{}]};record={'path':'analysis','status':'completed'}
        value=analysis_summary(self.root,item,record,{'state_load':None})
        self.assertEqual(value['metrics']['captured_s2_beats'],1);self.assertEqual(value['metrics']['di_ms'],[210]);self.assertEqual(value['metrics']['apd90_ms'],[280])
