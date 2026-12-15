"""Protect unattended evidence and reject changing the installed treatment."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile
from evaluation.remote.campaign import Campaign,runtime_identity


class RemoteCampaignTests(unittest.TestCase):
    def test_failed_phase_retains_exit_status_and_prevents_continuation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);campaign=Campaign(root)
            with self.assertRaisesRegex(RuntimeError,'exited 7'):
                campaign.step('preflight',[sys.executable,'-u','-c','print("retained evidence");raise SystemExit(7)'],os.environ,5)
            result=json.loads((root/'phases/preflight/result.json').read_text())
            self.assertEqual(result['exit_code'],7)
            self.assertIn('retained evidence',(root/'phases/preflight/stdout.log').read_text())

    def test_partial_checkpoint_keeps_completion_count_without_publishing_rates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'primary').mkdir();campaign=Campaign(root)
            summary=root/'primary/summary.json';summary.write_text(json.dumps({'cases':[{'passed':False}]}))
            self.assertEqual(campaign.refresh()['completed'],1)
            summary.write_text('{"cases":')
            saved=campaign.refresh()
            self.assertEqual(saved['completed'],1);self.assertFalse(saved['report_ready'])
            self.assertNotIn('acceptance_rate',saved)

    def test_runtime_must_match_frozen_wheel_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);package=root/'plugin/lib/python3.12/site-packages/autocarp';package.mkdir(parents=True)
            installed=package/'module.py';installed.write_text('known implementation')
            wheel=root/'plugin.whl'
            with zipfile.ZipFile(wheel,'w') as archive:archive.writestr('autocarp/module.py',installed.read_bytes())
            spec={'mcp_server':{'command':str(root/'plugin/bin/autocarp-mcp')},'wheel':str(wheel)}
            self.assertEqual(len(runtime_identity(spec)['installed_files']),1)
            installed.write_text('changed implementation')
            with self.assertRaisesRegex(ValueError,'differs from wheel'):runtime_identity(spec)
