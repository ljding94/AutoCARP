"""Delivery schema and real stdio calls use the unchanged source-bound core."""
import asyncio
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

from autocarp.completion import complete_study
from autocarp.mcp_server import deliver_workflow, mcp
from autocarp.workflow_delivery import _ALLOWED

ROOT = Path(__file__).resolve().parents[1]


class McpDeliveryOptionsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        source = self.root / 'inputs/vm.igb'
        source.parent.mkdir()
        header = b'x:2 y:1 z:1 t:3 type:float systeme:little_endian inc_t:5 org_t:7 unites_t:ms unites:mV'
        source.write_bytes(header.ljust(1024, b' ') + struct.pack('<6f', -80, -90, -70, -80, -60, -70))

        # Rendering is unrelated to delivery; parsing, measurement, bundle/cache
        # validation and all delivery operations below use the actual core.
        def plot(_operation, _path, options):
            prefix = Path(options['output_prefix'])
            prefix.with_suffix('.png').write_bytes(b'\x89PNG\r\n\x1a\nfixture\x00bytes')
            prefix.with_suffix('.csv').write_bytes(b'time_ms,Vm_mV\r\n7,-80\r\n12,-70\r\n17,-60\r\n')
            return {}
        with patch('autocarp.science_api.analyze_output', side_effect=plot):
            complete_study(str(self.root), recording_path='inputs/vm.igb')
        self.before = self.files()
        self.index = json.loads((self.root / 'completion.json').read_text())

    def files(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_schema_exposes_named_options_and_disallows_unknown_fields(self):
        tool = next(t for t in asyncio.run(mcp.list_tools()) if t.name == 'deliver_workflow')
        schema = tool.inputSchema
        options = schema['properties']['options']
        if '$ref' in options:
            options = schema['$defs'][options['$ref'].rsplit('/', 1)[1]]
        self.assertEqual(set(options['properties']), _ALLOWED | {'primary_component'})
        self.assertIs(options['additionalProperties'], False)
        self.assertEqual(set(schema['required']), {'workspace', 'options'})

    def assert_delivery(self, result, answer_name, png_name, csv_name):
        self.assertTrue(result['ok'])
        self.assertEqual(result['state'], 'completed')
        answer = json.loads((self.root / answer_name).read_text())
        self.assertEqual(set(answer), {'time_start_ms', 'frames', 'last_activation_ms', 'quantity_unit'})
        expected = {}
        for name in answer:
            ref = self.index['measurements'][name]
            value = json.loads((self.root / ref['path']).read_text())
            for part in ref['pointer'].strip('/').split('/'):
                value = value[part]
            expected[name] = value
        self.assertEqual(answer, expected)
        self.assertIsInstance(answer['frames'], int)
        self.assertIsInstance(answer['quantity_unit'], str)
        self.assertIsNone(answer['last_activation_ms'])
        for kind, destination in [('png', png_name), ('csv', csv_name)]:
            self.assertEqual((self.root / destination).read_bytes(), (self.root / self.index['plot'][kind]).read_bytes())
        for name, raw in self.before.items():
            self.assertEqual((self.root / name).read_bytes(), raw)
        self.assertFalse((self.root / 'original').exists())

    def options(self, prefix):
        return {'answers': prefix + '.json', 'plot_png': prefix + '.png', 'plot_csv': prefix + '.csv',
                'measurements': ['time_start_ms', 'frames', 'last_activation_ms', 'quantity_unit'],
                'primary_component': 'recording', 'receipt': prefix + '-receipt.json'}

    def test_direct_python_dict_call_remains_compatible(self):
        value = deliver_workflow(str(self.root), self.options('direct') | {'report_spec': None})
        self.assert_delivery(value, 'direct.json', 'direct.png', 'direct.csv')

    def test_stdio_rejects_schema_wrapper_before_writes_and_delivers_exact_facts_and_bytes(self):
        async def exercise():
            server = StdioServerParameters(command=sys.executable, args=['-m', 'autocarp.mcp_server'],
                                           cwd=ROOT, env=os.environ | {'PYTHONPATH': str(ROOT / 'src')})
            with tempfile.TemporaryFile(mode='w+') as errors:
                async with stdio_client(server, errlog=errors) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        invalid = await session.call_tool('deliver_workflow', {
                            'workspace': str(self.root), 'options': {'additionalProperties': self.options('blocked')}})
                        self.assertTrue(invalid.isError)
                        self.assertEqual(self.files(), self.before)
                        valid = await session.call_tool('deliver_workflow', {
                            'workspace': str(self.root), 'options': self.options('published')})
                        self.assertFalse(valid.isError, valid.content)
                        self.assert_delivery(valid.structuredContent, 'published.json', 'published.png', 'published.csv')
                        after = self.files()
                        reused = await session.call_tool('deliver_workflow', {
                            'workspace': str(self.root), 'options': self.options('published')})
                        self.assertFalse(reused.isError, reused.content)
                        self.assertEqual(reused.structuredContent, valid.structuredContent)
                        self.assertEqual(self.files(), after)
        asyncio.run(exercise())
