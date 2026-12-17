import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from autocarp.science import ScienceError
from autocarp.study_contract import ensure_writable, resolve_parameters
from autocarp.workflow_storage import hashes, locked, seal, verify_seal
from autocarp.workflows import manage_workflow
from autocarp.study_evidence import collect


class ManagedWorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'study'
        self.plan = {'schema_version': 1, 'title': 'Explicit protocol', 'components': [
            {'id': 'cell', 'study_id': 'cell-pacing', 'parameters': {'duration_ms': 1200, 'bcl_ms': 400}}]}

    def create(self):
        return manage_workflow('create', str(self.root), self.plan)

    def test_plan_defaults_and_requested_values_remain_distinct_and_drift_is_rejected(self):
        result = self.create(); item = result['components'][0]
        self.assertNotIn('model', item['requested_parameters'])
        self.assertEqual(item['parameters']['model'], 'tenTusscherPanfilov')
        path = self.root / 'workflow.json'; data = json.loads(path.read_text())
        data['components'][0]['parameters']['bcl_ms'] = 500; path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ScienceError, 'protocol changed'):
            manage_workflow('context', str(self.root))

    def test_bad_dependency_model_rejected_without_simulation(self):
        self.plan['components'].append({'id':'heart','study_id':'organ-pacing', 'parameters':{'mesh_prefix':'/missing'},'initial_state_from':'cell'})
        with self.assertRaisesRegex(ScienceError, 'same model'):
            self.create()
        self.assertFalse((self.root / 'original').exists())

    def test_seal_prevents_analysis_writes_and_detects_direct_mutation(self):
        self.root.mkdir(); (self.root / 'vm.igb').write_bytes(b'recorded data')
        receipt = seal(self.root)
        with self.assertRaisesRegex(ScienceError,'immutable'):
            ensure_writable(self.root / 'new' / 'analysis.json')
        verify_seal(self.root, receipt)
        (self.root / 'metadata.json').write_text('{}')
        with self.assertRaisesRegex(ScienceError,'changed'):
            verify_seal(self.root, receipt)

    def test_lock_rejects_concurrent_mutation(self):
        with locked(self.root):
            with self.assertRaisesRegex(ScienceError,'busy'):
                with locked(self.root):
                    self.fail('Acquired concurrent lock')

    def test_status_read_is_available_while_locked(self):
        self.create()
        with locked(self.root):
            self.assertEqual(manage_workflow('status',str(self.root))['title'],'Explicit protocol')

    def test_duplicate_create_preserves_evidence(self):
        self.create(); before = hashes(self.root)
        with self.assertRaisesRegex(ScienceError,'fresh'):
            self.create()
        self.assertEqual(hashes(self.root),before)

    def test_failed_execution_is_preserved_and_explicit_retry_uses_new_path(self):
        self.create()
        def fail(sid, path, params, timeout):
            path.mkdir(parents=True); (path/'study.json').write_text('{}')
            raise ScienceError('simulated failure')
        with patch('autocarp.studies.run_study',side_effect=fail):
            a=manage_workflow('run',str(self.root)); self.assertEqual(a['components'][0]['status'],'failed')
            before=hashes(self.root/'original')
            with self.assertRaisesRegex(ScienceError,'retry'):
                manage_workflow('run',str(self.root))
            b=manage_workflow('run',str(self.root),retry=True)
        self.assertEqual(before,hashes(self.root/'original'))
        self.assertEqual(b['components'][0]['path'],'attempts/cell/attempt-002')

    def test_protocol_validation_rejects_substitution_nan_and_boolean(self):
        for params in ({'model':'other'},{'duration_ms':float('nan')},{'duration_ms':True}):
            with self.assertRaises(ScienceError): resolve_parameters('cell-pacing',params)

    def test_report_context_distinguishes_cv_measurement_and_plot_sidecar(self):
        self.plan['components']=[{'id':'calibration','study_id':'conduction-velocity','parameters':{'velocity_m_per_s':.52}}]
        self.create();data=json.loads((self.root/'workflow.json').read_text())
        measurement='analysis/calibration/v001/cv.json';sidecar='figures/calibration/v001/cv.json'
        for relative,value in ((measurement,{'speed_m_per_s':.52}),(sidecar,{'plot':'iteration history'})):
            p=self.root/relative;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value))
        item=data['components'][0];item['attempts']=[{'path':'original/calibration','status':'completed'}]
        item['analysis']=[{'status':'completed','artifacts':[measurement,sidecar]}]
        (self.root/'workflow.json').write_text(json.dumps(data))
        value=manage_workflow('context',str(self.root))
        self.assertEqual(len(value['report_template']['claims']),1)
        self.assertEqual(value['report_template']['claims'][0]['value'],.52)

    def test_cv_iterations_are_explicit_not_ambiguous(self):
        for i in range(3):
            p=self.root/('iteration-'+str(i));p.mkdir(parents=True)
            (p/'vm.igb').write_bytes(b'private iteration fixture')
        (self.root/'results.dat').write_text('0.52 0.1 0.2 0.0667\n')
        value=collect(self.root,{'study_id':'conduction-velocity','parameters':{'velocity_m_per_s':.52},'execution_status':'succeeded'})
        self.assertTrue(value['evidence_complete'])
        self.assertEqual(len(value['outputs']['iteration_fields']),3)
        self.assertIsNone(value['outputs']['vm_igb'])

    def test_recovery_refuses_a_live_process_and_never_terminates_it(self):
        self.create();path=self.root/'original/cell';path.mkdir(parents=True)
        import os
        (path/'study.json').write_text(json.dumps({'execution_process':{'pid':os.getpid()}}))
        data=json.loads((self.root/'workflow.json').read_text())
        data['components'][0]['attempts']=[{'path':'original/cell','status':'running'}]
        (self.root/'workflow.json').write_text(json.dumps(data))
        with patch('autocarp.workflows.os.killpg') as probe:
            with self.assertRaisesRegex(ScienceError,'still exists'):
                manage_workflow('recover',str(self.root))
            probe.assert_called_once_with(os.getpid(),0)

    def test_cli_and_mcp_share_managed_protocol_resolution(self):
        from autocarp.mcp_server import manage_workflow as mcp_manage, WorkflowInput
        value=mcp_manage(WorkflowInput(action='create',workspace=str(self.root),plan=self.plan))
        self.assertTrue(value['ok'])
        from autocarp.cli import main
        from contextlib import redirect_stdout
        import io
        output=io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(['workflow','status',str(self.root),'--json']),0)
        self.assertEqual(json.loads(output.getvalue())['components'][0]['parameters'],value['components'][0]['parameters'])

    def test_state_load_receipt_uses_actual_stdout_and_frame_zero(self):
        self.root.mkdir(); (self.root/'simulation').mkdir()
        state=self.root/'INIT.sv'; state.write_text('DrouhardRoberge\n-80 # Vm\n')
        pts=self.root/'mesh.pts'; pts.write_text('2\n0 0 0\n1 0 0\n')
        vm=self.root/'simulation/vm.igb'
        vm.write_bytes(b'x:2 y:1 z:1 t:2 type:float systeme:little_endian inc_t:5 org_t:0 unites_t:ms unites:mV'.ljust(1024,b' ')+struct.pack('<4f',-80,-80,10,20))
        (self.root/'stdout.log').write_text('read_sv(): Initialization using file: private state\n')
        from autocarp.science import fingerprint
        manifest={'study_id':'organ-pacing','parameters':{'model':'DrouhardRoberge','mesh_prefix':str(pts.with_suffix(''))},'initial_state_source':fingerprint(state),'execution_status':'succeeded'}
        value=collect(self.root,manifest)
        self.assertTrue(value['state_load']['state_transfer_verified'])
        self.assertNotIn('private state',json.dumps(value))
        self.assertEqual(value['outputs']['vm_igb']['path'],str(vm.resolve()))
        self.assertEqual(value['field_clock']['time_end_ms'],5)
        (self.root/'stdout.log').write_text('no initialization')
        self.assertFalse(collect(self.root,manifest)['state_load']['state_transfer_verified'])


if __name__ == '__main__': unittest.main()
