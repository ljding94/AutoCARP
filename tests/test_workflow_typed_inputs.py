"""Typed workflow transport preserves protocols and authored narrative sources."""
import asyncio
from contextlib import redirect_stdout
import copy
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import ValidationError

from autocarp.cli import main
from autocarp.mcp_server import WorkflowInput, WorkflowPlan, mcp
from autocarp.science import ScienceError
from autocarp.workflow_reports import compose_narrative, write_inline_narrative
from autocarp.workflows import manage_workflow

ROOT = Path(__file__).resolve().parents[1]


class TypedWorkflowInputTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.plan = {'schema_version':1,'title':'Requested study','components':[
            {'id':'cell','study_id':'cell-pacing','parameters':{'bcl_ms':500,'duration_ms':1200.0}},
            {'id':'defaults','study_id':'cell-pacing','parameters':None},
            {'id':'omitted','study_id':'cell-pacing'}]}
        self.narrative = {'summary':'Authored summary.','methods':['Authored method.'],
                          'results':['Authored result.'],'limitations':['Authored limit.'],'conclusions':['Authored conclusion.']}
        self.template = {'schema_version':1,'title':'Study','study_type':'cell','artifacts':[],
                         'claims':[{'label':'Measured','value':1.25,'unit':'mV','source_id':'actual','pointer':'/measured'}]}

    def files(self):
        return {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_typed_plan_preserves_omitted_null_and_scientific_scalar_types(self):
        value = WorkflowPlan.model_validate(self.plan).model_dump(exclude_unset=True)
        self.assertEqual(value,self.plan)
        self.assertIsInstance(value['components'][0]['parameters']['bcl_ms'],int)
        self.assertIsInstance(value['components'][0]['parameters']['duration_ms'],float)
        self.assertIsNone(value['components'][1]['parameters'])
        self.assertNotIn('parameters',value['components'][2])
        for bad in ({'schema_version':True},{'components':[]},{'unexpected':1}):
            with self.assertRaises(ValidationError):WorkflowPlan.model_validate(self.plan|bad)

    def test_stdio_schema_and_plan_creation_round_trip_without_partial_state(self):
        async def exercise():
            server = StdioServerParameters(command=sys.executable,args=['-m','autocarp.mcp_server'],cwd=ROOT,
                                           env=os.environ|{'PYTHONPATH':str(ROOT/'src')})
            with tempfile.TemporaryFile(mode='w+') as errors:
                async with stdio_client(server,errlog=errors) as (read,write):
                    async with ClientSession(read,write) as session:
                        await session.initialize()
                        tool = next(t for t in (await session.list_tools()).tools if t.name=='manage_workflow')
                        self.assertEqual(set(tool.inputSchema['$defs']['WorkflowPlan']['properties']),{'schema_version','title','components'})
                        self.assertEqual(set(tool.inputSchema['$defs']['WorkflowNarrative']['properties']),set(self.narrative))
                        target = self.root/'planned'
                        for bad in (self.plan|{'schema_version':True},self.plan|{'components':[{'study_id':'cell-pacing'}]}):
                            result = await session.call_tool('manage_workflow',{'params':{'action':'create','workspace':str(target),'plan':bad}})
                            self.assertTrue(result.isError)
                            self.assertFalse(target.exists())
                        result = await session.call_tool('manage_workflow',{'params':{'action':'create','workspace':str(target),'plan':self.plan}})
                        self.assertFalse(result.isError,result.content)
                        self.assertTrue(result.structuredContent['ok'])
                        components = result.structuredContent['components']
                        self.assertEqual(components[0]['requested_parameters'],self.plan['components'][0]['parameters'])
                        self.assertIsNone(components[1]['requested_parameters'])
                        self.assertEqual(components[2]['requested_parameters'],{})
        asyncio.run(exercise())

    def test_invalid_inline_narrative_and_ambiguous_sources_make_no_writes(self):
        missing = self.root/'never-created'
        invalid = ['plain text',self.narrative|{'extra':'field'},self.narrative|{'methods':[]},
                   self.narrative|{'summary':' '},self.narrative|{'results':[float('nan')]}]
        for value in invalid:
            with self.subTest(value=value),self.assertRaises(ScienceError):
                manage_workflow('report',str(missing),narrative=value)
            self.assertFalse(missing.exists())
        for kwargs in ({'action':'create'},{'action':'report','narrative_path':'source.json'},
                       {'action':'report','spec_path':'spec.json'}):
            with self.assertRaises(ScienceError):manage_workflow(workspace=str(missing),narrative=self.narrative,**kwargs)
            self.assertFalse(missing.exists())

    def test_exact_persisted_size_is_validated_before_any_source_write(self):
        value = self.narrative|{'methods':['m'*17000]*12}
        base = len(json.dumps(value).encode())
        value['summary'] += 's'*(204800-base)
        self.assertEqual(len(json.dumps(value).encode()),204800)
        self.assertGreater(len(json.dumps(value,indent=2).encode())+1,204800)
        before = self.files()
        with self.assertRaises(ScienceError):write_inline_narrative(self.root,value)
        self.assertEqual(self.files(),before)
        with self.assertRaises(ScienceError):manage_workflow('report',str(self.root/'missing'),narrative=value)
        self.assertEqual(self.files(),before)

    def test_versioned_sources_preserve_authored_text_and_existing_claims(self):
        template = copy.deepcopy(self.template)
        first = write_inline_narrative(self.root,self.narrative)
        raw = Path(first).read_bytes()
        composed = compose_narrative(self.root,template,first)
        spec = json.loads(Path(composed['spec_path']).read_text())
        self.assertEqual({k:spec[k] for k in self.narrative},self.narrative)
        self.assertEqual(spec['claims'],self.template['claims'])
        self.assertEqual(template,self.template)
        second = write_inline_narrative(self.root,self.narrative)
        self.assertNotEqual(first,second)
        self.assertEqual(Path(first).read_bytes(),raw)
        self.assertEqual(json.loads(Path(second).read_text()),self.narrative)

    def prepare_report_state(self):
        manage_workflow('create',str(self.root),{'schema_version':1,'title':'Study','components':[{'id':'cell','study_id':'cell-pacing'}]})
        data = json.loads((self.root/'workflow.json').read_text())
        data['components'][0].update(attempts=[{'path':'original/cell','status':'completed'}],
                                     analysis=[{'status':'completed'}],replays=[{'path':'replay/cell/v001','status':'completed'}])
        (self.root/'workflow.json').write_text(json.dumps(data))

    def test_cli_inline_narrative_reuses_existing_composition(self):
        self.prepare_report_state()
        output = io.StringIO()
        with patch('autocarp.workflows._context',return_value={'report_template':self.template}),patch('autocarp.report_preflight.check_report_spec',return_value={'ready':False}),redirect_stdout(output):
            code = main(['workflow','report',str(self.root),'--narrative-json',json.dumps(self.narrative),'--json'])
        self.assertEqual(code,1)  # The controlled renderer preflight requests revision.
        self.assertEqual(json.loads(output.getvalue())['status'],'needs_revision')
        self.assertEqual(json.loads((self.root/'agent-narrative-001.json').read_text()),self.narrative)
        spec = json.loads((self.root/'report-spec-001.json').read_text())
        self.assertEqual(spec['claims'],self.template['claims'])
        self.assertEqual(spec['summary'],self.narrative['summary'])

    def test_stdio_inline_narrative_round_trip_uses_actual_versioned_source(self):
        self.prepare_report_state()
        code = ('from autocarp import workflows,report_preflight\n'
                'workflows._context=lambda root,data: {"report_template":'+repr(self.template)+'}\n'
                'report_preflight.check_report_spec=lambda *a,**kw: {"ready":False}\n'
                'from autocarp.mcp_server import main\nmain()\n')
        async def exercise():
            server = StdioServerParameters(command=sys.executable,args=['-c',code],cwd=ROOT,
                                           env=os.environ|{'PYTHONPATH':str(ROOT/'src')})
            with tempfile.TemporaryFile(mode='w+') as errors:
                async with stdio_client(server,errlog=errors) as (read,write):
                    async with ClientSession(read,write) as session:
                        await session.initialize()
                        before = self.files()
                        invalid = await session.call_tool('manage_workflow',{'params':{'action':'report','workspace':str(self.root),'narrative':'plain text'}})
                        self.assertTrue(invalid.isError)
                        self.assertEqual(self.files(),before)
                        result = await session.call_tool('manage_workflow',{'params':{'action':'report','workspace':str(self.root),'narrative':self.narrative}})
                        self.assertFalse(result.isError,result.content)
                        self.assertEqual(result.structuredContent['status'],'needs_revision')
        asyncio.run(exercise())
        self.assertEqual(json.loads((self.root/'agent-narrative-001.json').read_text()),self.narrative)
        spec = json.loads((self.root/'report-spec-001.json').read_text())
        self.assertEqual(spec['claims'],self.template['claims'])
        self.assertEqual({k:spec[k] for k in self.narrative},self.narrative)
