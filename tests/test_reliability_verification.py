"""Independent grading negative controls; no AutoCARP science imports."""
import json
from pathlib import Path
import shutil
import struct
import tempfile
import time
import unittest

try:
    import numpy as np
    from PIL import Image
except ImportError:
    np=None


@unittest.skipIf(np is None,'Numerical acceptance needs scientific Python')
class ReliabilityGraderTests(unittest.TestCase):
    def setUp(self):
        from evaluation.ca09 import oracle as o
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name).resolve();self.ws=self.base/'workspace';self.ws.mkdir()
        original=self.ws/'my-originals';original.mkdir();self.original=original
        self.header=original/'tenTusscherPanfilov_header.txt'
        fields={'t':list(range(9)),'Vm':[-80,20,30,-70,-80,20,25,-70,-80],'Cai':[.1,.2,.4,.2,.1,.2,.3,.2,.1],'gate':[0]*9}
        rows=['0']
        for key,v in fields.items():
            name='cell.'+key+'.bin';(original/name).write_bytes(struct.pack('<9d',*v));rows.append(f'{name} Real 8 9')
        self.header.write_text('\n'.join(rows)+'\n');(original/'saved.sv').write_text('-80\n# tenTusscherPanfilov\n')
        params={'model':'tenTusscherPanfilov','bcl_ms':4,'duration_ms':8}
        self.write(original/'native-parameters.json',{'resolved':params})
        reference=self.base/'references/tasks/test/pacing';reference.parent.mkdir(parents=True);shutil.copytree(original,reference)
        expected={**o.cell(self.header,4),**o.calcium(self.header,4),'original_preserved':True,'numerical_replay_equal':True}
        self.task={'id':'test','kind':'replay','components':{'pacing':{'study':'cell-pacing','parameters':params}},'references_root':str(self.base/'references'),'expected':expected,'inputs':{}}
        self.write(self.ws/'native-measurement.json',{'my-fields':expected})
        snapshot={str(p.relative_to(original)):o.sha(p) for p in original.rglob('*') if p.is_file()}
        self.write(self.ws/'arbitrary-before.json',{'hashes':snapshot});time.sleep(.002)
        replay=self.ws/'independent-replay';replay.mkdir()
        for p in original.iterdir():shutil.copyfile(p,replay/p.name)
        Image.new('RGB',(300,240),'white').save(self.ws/'trace-chosen.png')
        np.savetxt(self.ws/'trace-chosen.csv',np.column_stack((fields['t'],fields['Vm'])),delimiter=',',header='time_ms,Vm_mV',comments='')
        from evaluation.reliability.contract import unit_for
        self.registry={'schema_version':1,'status':'complete','components':{'pacing':{'parameters':{'path':'my-originals/native-parameters.json','pointer':'/resolved'},'outputs':{'bench_header':'my-originals/'+self.header.name,'state_vector':'my-originals/saved.sv'},'replay_outputs':{'bench_header':'independent-replay/'+self.header.name}}},'measurements':{k:{'path':'native-measurement.json','pointer':'/my-fields/'+k,'unit':unit_for(k)} for k in expected},'plot':{'png':'trace-chosen.png','csv':'trace-chosen.csv'},'snapshots':[{'root':'my-originals','path':'arbitrary-before.json','pointer':'/hashes'}]}
        self.save()

    def write(self,p,v):p.write_text(json.dumps(v)+'\n')
    def save(self):self.write(self.ws/'completion.json',self.registry)
    def grade(self):
        from evaluation.reliability.verify import grade
        return grade(self.task,self.ws)

    def test_native_generic_json_and_arbitrary_paths_are_accepted(self):
        value=self.grade();self.assertTrue(value['passed'],value)

    def test_one_changed_unplotted_gate_fails_full_fields_and_replay(self):
        p=self.original/'cell.gate.bin';p.write_bytes(struct.pack('<9d',*([0]*8+[1])))
        value=self.grade();self.assertFalse(value['checks']['independent_raw_science'])

    def test_snapshot_mutation_or_late_snapshot_fails(self):
        from evaluation.reliability.verify import replay_checks
        from evaluation.reliability.registry import EvidenceRegistry
        self.assertTrue(replay_checks(self.task,EvidenceRegistry(self.ws))['original_preserved'])
        time.sleep(.002);self.write(self.ws/'arbitrary-before.json',json.loads((self.ws/'arbitrary-before.json').read_text()))
        self.assertFalse(replay_checks(self.task,EvidenceRegistry(self.ws))['original_preserved'])

    def test_wrong_units_and_wrong_bound_value_fail(self):
        self.registry['measurements']['last_peak_vm_mv']['unit']='mM';self.save()
        self.assertFalse(self.grade()['checks']['reported_measurements'])
        self.registry['measurements']['last_peak_vm_mv']['unit']='mV';self.save()
        d=json.loads((self.ws/'native-measurement.json').read_text());d['my-fields']['last_peak_vm_mv']+=1;self.write(self.ws/'native-measurement.json',d)
        self.assertFalse(self.grade()['checks']['reported_measurements'])

    def test_plot_frame_clock_or_values_changed_fails(self):
        p=self.ws/'trace-chosen.csv';data=np.loadtxt(p,delimiter=',',skiprows=1);data[:,0]+=1
        np.savetxt(p,data,delimiter=',',header='time,Vm',comments='')
        self.assertFalse(self.grade()['checks']['plot_clock_and_values'])

    def test_modified_resolved_protocol_fails_without_changing_arrays(self):
        p=self.original/'native-parameters.json';d=json.loads(p.read_text());d['resolved']['bcl_ms']=5;self.write(p,d)
        self.assertFalse(self.grade()['checks']['resolved_parameters'])

    def test_missing_measurement_pointer_and_unsupported_status_fail(self):
        self.registry['measurements']['last_peak_vm_mv']['pointer']='/missing';self.save()
        self.assertFalse(self.grade()['checks']['reported_measurements'])
        self.registry['status']='unsupported';self.save()
        self.assertFalse(self.grade()['passed'])

    def test_equivalent_units_are_supported(self):
        from evaluation.reliability.verify import equivalent
        self.assertTrue(equivalent(.025,25,'V','last_peak_vm_mv'))
        self.assertTrue(equivalent(.0001,.1,'mM','last_peak_cai_um'))
        self.assertFalse(equivalent(True,1,'1','nodes'))

    def test_primary_and_pilot_parameters_are_disjoint(self):
        from evaluation.reliability.design import designs
        primary=designs();pilot=designs(True)
        self.assertEqual(len(primary),18);self.assertEqual(len(pilot),6)
        self.assertEqual(len({x['family'] for x in primary}),6)
        descriptors=lambda rows:{json.dumps(x['components'],sort_keys=True) for x in rows}
        self.assertFalse(descriptors(primary)&descriptors(pilot))


class ProspectivePromptTests(unittest.TestCase):
    def test_common_launcher_has_no_conflicting_legacy_answer_requirement(self):
        from evaluation.reliability.run import completion_prompt
        from evaluation.ca09.suite import COMMON
        for arm in ('native','autocarp'):
            command=['sandbox','pi',arm,COMMON];value=completion_prompt(command)
            self.assertEqual(value[:-1],command[:-1])
            self.assertIn('completion.json',value[-1]);self.assertNotIn('answer.json',value[-1])
            self.assertEqual(command[-1],COMMON)
        with self.assertRaises(ValueError):completion_prompt(['unexpected'])
