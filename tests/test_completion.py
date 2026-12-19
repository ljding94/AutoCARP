import asyncio
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from autocarp.completion import complete_study
from autocarp.science import ScienceError


class CompletionTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name).resolve()
        source=self.root/'inputs/vm.igb';source.parent.mkdir();source.write_bytes(b'x:2 y:1 z:1 t:3 type:float systeme:little_endian inc_t:5 org_t:7 unites_t:ms unites:mV'.ljust(1024,b' ')+struct.pack('<6f',-80,-80,20,-20,30,20));self.source=source

    def plot(self,operation,path,options):
        prefix=Path(options['output_prefix']);prefix.with_suffix('.png').write_bytes(b'PNG fixture');prefix.with_suffix('.csv').write_text('time_ms,Vm_mV\n7,-80\n12,20\n17,30\n');return {}

    def test_supplied_recording_completes_once_without_simulation_and_detects_modified_artifact(self):
        with patch('autocarp.science_api.analyze_output',side_effect=self.plot),patch('autocarp.workflows.manage_workflow') as workflow:
            result=complete_study(str(self.root),recording_path='inputs/vm.igb')
            self.assertEqual(result['state'],'completed');self.assertFalse(result['simulation_started']);workflow.assert_not_called()
            self.assertEqual((self.root/'completion.json').stat().st_mode & 0o222,0)
            self.assertTrue(result['generated_index_read_only']);self.assertEqual(result['next_action']['action'],'finish')
            self.assertNotIn('scientific_verification',result);self.assertIn('validation_scope',result)
            self.assertEqual(result['measurements']['time_start_ms'],7);self.assertEqual(result['measurements']['time_end_ms'],17)
            self.assertEqual(set(json.loads((self.root/'completion.json').read_text())['components']),{'recording'})
            before={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
            self.assertEqual(complete_study(str(self.root),recording_path='inputs/vm.igb'),result)
            self.assertEqual(before,{str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
            (self.root/'analysis/recording/v001/node-zero.csv').write_text('edited')
            with self.assertRaisesRegex(ScienceError,'changed'):complete_study(str(self.root),recording_path='inputs/vm.igb')

    def test_source_alias_retarget_and_changed_request_are_refused(self):
        real=self.root/'provided.igb';self.source.rename(real);self.source.symlink_to(real)
        with patch('autocarp.science_api.analyze_output',side_effect=self.plot):complete_study(str(self.root),recording_path='inputs/vm.igb')
        with self.assertRaisesRegex(ScienceError,'request changed'):complete_study(str(self.root),recording_path='inputs/vm.igb',output='other.json')
        other=self.root/'other.igb';other.write_bytes(real.read_bytes());self.source.unlink();self.source.symlink_to(other)
        with self.assertRaisesRegex(ScienceError,'changed'):complete_study(str(self.root),recording_path='inputs/vm.igb')

    def test_named_recording_delivery_preserves_data_without_simulation(self):
        from autocarp.workflows import manage_workflow
        with patch('autocarp.science_api.analyze_output',side_effect=self.plot),patch('autocarp.workflows._run') as simulate:
            complete_study(str(self.root),recording_path='inputs/vm.igb')
            options={'answers':'answer.json','plot_png':'figure.png','plot_csv':'figure.csv'}
            result=manage_workflow('deliver',str(self.root),delivery_options=options)
            self.assertEqual(result['state'],'completed');simulate.assert_not_called()
            self.assertEqual(json.loads((self.root/'answer.json').read_text())['time_start_ms'],7)
            self.assertEqual(manage_workflow('deliver',str(self.root),delivery_options=options),result)
            self.assertFalse((self.root/'original').exists())

    def test_explicit_permission_bypass_and_index_edit_are_detected_on_reuse(self):
        with patch('autocarp.science_api.analyze_output',side_effect=self.plot):complete_study(str(self.root),recording_path='inputs/vm.igb')
        index=self.root/'completion.json';index.chmod(0o644);d=json.loads(index.read_text());d['report']={'provenance':'unrequested'};index.write_text(json.dumps(d))
        with self.assertRaisesRegex(ScienceError,'changed'):complete_study(str(self.root),recording_path='inputs/vm.igb')

    def test_corrupt_index_structure_has_a_controlled_failure(self):
        with patch('autocarp.science_api.analyze_output',side_effect=self.plot):complete_study(str(self.root),recording_path='inputs/vm.igb')
        index=self.root/'completion.json';index.chmod(0o644);index.write_text('{}')
        with self.assertRaisesRegex(ScienceError,'invalid or changed'):complete_study(str(self.root),recording_path='inputs/vm.igb')

    def test_ambiguous_mode_unsafe_or_existing_output_never_starts_science(self):
        with patch('autocarp.workflows.manage_workflow') as workflow,patch('autocarp.recording_bundle.recording_bundle') as bundle:
            for opts in ({},{'study_id':'cell-pacing','recording_path':'inputs/vm.igb'},{'recording_path':'inputs/vm.igb','parameters':{'duration_ms':10}},{'recording_path':'inputs/vm.igb','output':'../escape.json'},{'study_id':'unsupported'},{'study_id':'cell-pacing','wait_s':True},{'recording_path':'inputs/missing.igb'},{'study_id':'cell-pacing','output':'.autocarp-completion.json'},{'study_id':'cell-pacing','output':'workflow.json'}):
                with self.subTest(opts=opts),self.assertRaises(ScienceError):complete_study(str(self.root),**opts)
            (self.root/'completion.json').write_text('preserve')
            with self.assertRaises(ScienceError):complete_study(str(self.root),study_id='cell-pacing')
            workflow.assert_not_called();bundle.assert_not_called();self.assertEqual((self.root/'completion.json').read_text(),'preserve')

    def test_analysis_failure_preserves_partial_bundle_and_never_implicitly_retries(self):
        with patch('autocarp.science_api.analyze_output',side_effect=ScienceError('plot fixture failure')):
            with self.assertRaises(ScienceError):complete_study(str(self.root),recording_path='inputs/vm.igb')
        self.assertTrue((self.root/'analysis/recording/v001/failure.json').is_file());self.assertFalse((self.root/'completion.json').exists())
        with patch('autocarp.recording_bundle.recording_bundle') as bundle:
            with self.assertRaisesRegex(ScienceError,'Previous completion failed'):complete_study(str(self.root),recording_path='inputs/vm.igb')
            bundle.assert_not_called()

    def test_running_request_resumes_without_recreating_or_changing_protocol(self):
        calls=[]
        def workflow(action,workspace,*args,**kwargs):
            calls.append(action)
            if action=='advance':return {'state':'running','revision':2}
            return {}
        with patch('autocarp.workflows.manage_workflow',side_effect=workflow):
            a=complete_study(str(self.root),study_id='cell-pacing',parameters={'bcl_ms':500},wait_s=0)
            b=complete_study(**a['next_action']['arguments']|{'wait_s':0})
            self.assertEqual(b['state'],'running');self.assertEqual(calls,['create','advance','advance'])
            with self.assertRaisesRegex(ScienceError,'request changed'):complete_study(str(self.root),study_id='cell-pacing',parameters={'bcl_ms':600},wait_s=0)

    def test_flat_mcp_arguments_reach_the_shared_core(self):
        from autocarp.mcp_server import mcp
        with patch('autocarp.completion.complete_study',return_value={'state':'completed'}) as core:
            _,value=asyncio.run(mcp.call_tool('complete_study',{'workspace':str(self.root),'recording_path':'inputs/vm.igb'}))
        self.assertTrue(value['ok']);self.assertEqual(value['state'],'completed');self.assertEqual(core.call_args.args[4],'inputs/vm.igb')

    def test_failed_worker_is_observed_without_starting_another_job(self):
        def initial(action,*args,**kwargs):
            if action=='advance':
                (self.root/'workflow-job.json').write_text('{}')
                return {'state':'running','revision':2}
            return {}
        with patch('autocarp.workflows.manage_workflow',side_effect=initial):complete_study(str(self.root),study_id='cell-pacing',wait_s=0)
        with patch('autocarp.workflows.manage_workflow',return_value={'state':'failed'}) as workflow:
            with self.assertRaisesRegex(ScienceError,'did not complete'):complete_study(str(self.root),study_id='cell-pacing',wait_s=0)
        self.assertEqual([c.args[0] for c in workflow.call_args_list],['poll'])

    def test_dedicated_recording_tool_has_no_simulation_parameters_and_reuses_the_same_core(self):
        from autocarp.mcp_server import mcp
        tool=next(t for t in asyncio.run(mcp.list_tools()) if t.name=='analyze_recording')
        self.assertEqual(set(tool.inputSchema['properties']),{'workspace','recording_path'})
        with patch('autocarp.completion.complete_study',return_value={'state':'completed','simulation_started':False}) as core:
            _,value=asyncio.run(mcp.call_tool('analyze_recording',{'workspace':str(self.root),'recording_path':'inputs/vm.igb'}))
        self.assertTrue(value['ok']);self.assertFalse(value['simulation_started'])
        core.assert_called_once_with(str(self.root),recording_path='inputs/vm.igb',output='completion.json')
