"""Complete-study file publication reuses the shared delivery after releasing locks."""
import asyncio
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from autocarp.cli import main
from autocarp.completion import complete_study
from autocarp.science import ScienceError

ROOT = Path(__file__).resolve().parents[1]


class CompletionDeliveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root/'inputs/vm.igb'
        self.source.parent.mkdir()
        header = b'x:2 y:1 z:1 t:3 type:float systeme:little_endian inc_t:5 org_t:7 unites_t:ms unites:mV'
        self.source.write_bytes(header.ljust(1024,b' ')+struct.pack('<6f',-80,-90,-70,-80,-60,-70))
        self.options = {'answers':'published.json','plot_png':'published.png','plot_csv':'published.csv',
                        'measurements':['time_start_ms','last_activation_ms','quantity_unit']}

    def plot(self, _operation, _path, options):
        prefix = Path(options['output_prefix'])
        prefix.with_suffix('.png').write_bytes(b'PNG fixture\x00bytes')
        prefix.with_suffix('.csv').write_bytes(b'time_ms,Vm_mV\n7,-80\n12,-70\n17,-60\n')
        return {}

    def files(self):
        return {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def assert_published(self, value):
        self.assertEqual(value['state'],'completed')
        self.assertEqual(value['delivery']['state'],'completed')
        self.assertFalse(value['simulation_started'])
        self.assertFalse((self.root/'original').exists())
        self.assertEqual(json.loads((self.root/'published.json').read_text()),
                         {k:value['measurements'][k] for k in self.options['measurements']})
        index = json.loads((self.root/'completion.json').read_text())
        for kind in ('png','csv'):
            self.assertEqual((self.root/('published.'+kind)).read_bytes(),(self.root/index['plot'][kind]).read_bytes())

    def test_provided_recording_delivers_after_lock_release_and_reuses_without_rerun(self):
        source = self.source.read_bytes()
        with patch('autocarp.science_api.analyze_output',side_effect=self.plot) as render, patch('autocarp.workflows._run') as simulate:
            value = complete_study(str(self.root),recording_path='inputs/vm.igb',delivery_options=self.options)
            self.assert_published(value)
            after = self.files()
            self.assertEqual(complete_study(str(self.root),recording_path='inputs/vm.igb',delivery_options=self.options),value)
            self.assertEqual(self.files(),after)
            self.assertEqual(self.source.read_bytes(),source)
            render.assert_called_once();simulate.assert_not_called()
            # Adding delivery never changes the saved science-only result.
            legacy = complete_study(str(self.root),recording_path='inputs/vm.igb')
            self.assertNotIn('delivery',legacy)
            self.assertEqual(legacy['artifact_index'],value['artifact_index'])
            (self.root/'published.csv').write_text('edited')
            with self.assertRaisesRegex(ScienceError,'changed'):
                complete_study(str(self.root),recording_path='inputs/vm.igb',delivery_options=self.options)

    def test_invalid_delivery_rejects_before_science_or_workspace_writes(self):
        before = self.files()
        invalid = [{},{'unknown':'file'},{'answers':'../escape.json'},
                   {'answers':'completion.json'},{'answers':'delivery-001.json'},{'answers':'original/result.json'},
                   {'answers':'same','plot_png':'same'}, {'answers':{'type':'string'}},
                   {'answers':'out.json','measurements':[float('nan')]},
                   {'answers':'out.json','primary_component':'other'},
                   {'report_directory':'report'}]
        with patch('autocarp.completion._complete_study') as scientific:
            for options in invalid:
                with self.subTest(options=options),self.assertRaises(ScienceError):
                    complete_study(str(self.root),recording_path='inputs/vm.igb',delivery_options=options)
                self.assertEqual(self.files(),before)
            scientific.assert_not_called()

    def test_running_resume_retains_delivery_and_exact_scientific_request(self):
        calls = []
        def workflow(action,*_args,**_kwargs):
            calls.append(action)
            return {'state':'running','revision':1} if action=='advance' else {}
        with patch('autocarp.workflows.manage_workflow',side_effect=workflow):
            value = complete_study(str(self.root),study_id='cell-pacing',parameters={'bcl_ms':500},wait_s=0,delivery_options=self.options)
            action = value['next_action']['arguments']
            self.assertEqual(action['delivery_options'],self.options)
            self.assertEqual(action['parameters'],{'bcl_ms':500})
            repeated = complete_study(**(action|{'wait_s':0}))
            self.assertEqual(repeated['state'],'running')
            self.assertEqual(calls,['create','advance','advance'])
            self.assertFalse((self.root/'published.json').exists())

    def test_missing_report_returns_narrative_action_and_original_completion_request(self):
        from autocarp.workflow_finish import finish_delivery
        facts = {'components':[{'execution':'completed','analysis':'completed','replay':'completed'}],
                 'report_paths':None,'narrative_path':str(self.root/'narrative.json'),
                 'narrative_template':{'summary':'','methods':[],'results':[],'limitations':[],'conclusions':[]}}
        options = {'answers':'answers.json','report_directory':'report'}
        before = self.files()
        with patch('autocarp.completion._complete_study',return_value={'state':'completed'}), patch('autocarp.workflow_finish.brief',return_value=facts), patch('autocarp.workflows.manage_workflow',side_effect=lambda action,root,delivery_options:finish_delivery(root,{},delivery_options)):
            value = complete_study(str(self.root),study_id='cell-pacing',parameters={'bcl_ms':500},delivery_options=options)
        self.assertEqual(value['state'],'awaiting_narrative')
        self.assertEqual(value['next_action']['params']['action'],'report')
        self.assertEqual(value['completion_action']['arguments']['delivery_options'],options)
        self.assertEqual(value['completion_action']['arguments']['parameters'],{'bcl_ms':500})
        self.assertEqual(self.files(),before)

    def test_direct_mcp_python_dict_options_use_the_same_validation_and_core(self):
        from autocarp.mcp_server import complete_study as tool
        with patch('autocarp.science_api.analyze_output',side_effect=self.plot):
            value = tool(str(self.root),recording_path='inputs/vm.igb',delivery_options=self.options)
        self.assertTrue(value['ok'])
        self.assert_published(value)

    def test_cli_delivery_options_publish_actual_recording_files(self):
        output = io.StringIO()
        with patch('autocarp.science_api.analyze_output',side_effect=self.plot),redirect_stdout(output):
            code = main(['complete',str(self.root),'--recording','inputs/vm.igb','--delivery-options',json.dumps(self.options),'--json'])
        self.assertEqual(code,0)
        self.assert_published(json.loads(output.getvalue()))

    def test_stdio_complete_delivery_and_cached_file_reuse(self):
        # Prepare the cached scientific bundle with only plotting replaced. The
        # stdio completion/delivery then runs without mocks, including recursive
        # recording integrity checks under the workflow lock.
        with patch('autocarp.science_api.analyze_output',side_effect=self.plot):
            complete_study(str(self.root),recording_path='inputs/vm.igb')
        async def exercise():
            server = StdioServerParameters(command=sys.executable,args=['-m','autocarp.mcp_server'],cwd=ROOT,
                                           env=os.environ|{'PYTHONPATH':str(ROOT/'src')})
            with tempfile.TemporaryFile(mode='w+') as errors:
                async with stdio_client(server,errlog=errors) as (read,write):
                    async with ClientSession(read,write) as session:
                        await session.initialize()
                        result = await session.call_tool('complete_study',{'workspace':str(self.root),'recording_path':'inputs/vm.igb','delivery_options':self.options})
                        self.assertFalse(result.isError,result.content)
                        self.assert_published(result.structuredContent)
                        after = self.files()
                        repeat = await session.call_tool('complete_study',{'workspace':str(self.root),'recording_path':'inputs/vm.igb','delivery_options':self.options})
                        self.assertEqual(repeat.structuredContent,result.structuredContent)
                        self.assertEqual(self.files(),after)
        asyncio.run(exercise())

    def test_stdio_running_action_matches_public_schema_and_replays(self):
        # Synthetic running scheduler only: actual completion request freezing,
        # action construction and MCP transport/validation are exercised. A shim
        # makes the poll nonblocking so the second exact action need not wait 30s.
        server_code = '''from autocarp import completion, workflows
original = completion._complete_study
def nonblocking(workspace,study_id,parameters,component_id,recording_path,output,wait_s,timeout_s,budget_s):
 return original(workspace,study_id,parameters,component_id,recording_path,output,0,timeout_s,budget_s)
def scheduler(action,*args,**kwargs):
 return {'state':'running','revision':1} if action=='advance' else {}
completion._complete_study = nonblocking
workflows.manage_workflow = scheduler
from autocarp.mcp_server import main
main()
'''
        async def exercise():
            from jsonschema import validate
            server = StdioServerParameters(command=sys.executable,args=['-c',server_code],cwd=ROOT,
                                           env=os.environ|{'PYTHONPATH':str(ROOT/'src')})
            with tempfile.TemporaryFile(mode='w+') as errors:
                async with stdio_client(server,errlog=errors) as (read,write):
                    async with ClientSession(read,write) as session:
                        await session.initialize()
                        tool = next(t for t in (await session.list_tools()).tools if t.name=='complete_study')
                        before = self.files()
                        for invalid_bound in ({'timeout_s':0},{'budget_s':14401},{'timeout_s':True}):
                            invalid = await session.call_tool('complete_study',{'workspace':str(self.root),'study_id':'cell-pacing','delivery_options':self.options}|invalid_bound)
                            self.assertTrue(invalid.isError)
                            self.assertEqual(self.files(),before)
                        result = await session.call_tool('complete_study',{'workspace':str(self.root),'study_id':'cell-pacing','wait_s':0,'timeout_s':240,'budget_s':600,'delivery_options':self.options})
                        self.assertFalse(result.isError,result.content)
                        value = result.structuredContent
                        self.assertEqual(value['state'],'running')
                        arguments = value['next_action']['arguments']
                        self.assertEqual(arguments['timeout_s'],240)
                        self.assertEqual(arguments['budget_s'],600)
                        self.assertEqual(arguments['delivery_options'],self.options)
                        validate(arguments,tool.inputSchema)
                        repeat = await session.call_tool('complete_study',arguments)
                        self.assertFalse(repeat.isError,repeat.content)
                        self.assertEqual(repeat.structuredContent['state'],'running')
                        self.assertEqual(repeat.structuredContent['next_action']['arguments'],arguments)
        asyncio.run(exercise())
