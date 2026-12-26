"""Failure-sensitive tests for the CA-20 unseen scientific benchmark suite."""
from __future__ import annotations

import ast
from collections import Counter
import inspect
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile

try:
    import numpy as np
    from PIL import Image
except ImportError:
    np = None
    Image = None

REPO = Path(__file__).resolve().parents[1]


class UnseenStructureAndIndependenceTests(unittest.TestCase):
    def test_track_counts_and_disjointness(self):
        from evaluation.expanded.design import designs as ca16_designs
        from evaluation.reliability.design import designs as ca18_designs
        from evaluation.unseen.design import (
            ALL_TRACKS, TRACK_CONTROL, TRACK_SMOKE, TRACK_TIER2, TRACK_TIER3, designs,
        )

        all_items = designs(ALL_TRACKS)
        counts = Counter(item['track'] for item in all_items)
        self.assertEqual(counts[TRACK_TIER2], 6)
        self.assertEqual(counts[TRACK_TIER3], 6)
        self.assertEqual(counts[TRACK_CONTROL], 3)
        self.assertEqual(counts[TRACK_SMOKE], 2)

        # Tier 1 (18) + Tier 2 (6) + Tier 3 (6) = 30 primary scored tasks.
        self.assertEqual(len(ca16_designs()) + counts[TRACK_TIER2] + counts[TRACK_TIER3], 30)

        ids = [item['id'] for item in all_items]
        self.assertEqual(len(ids), len(set(ids)))
        prior_ids = {t['id'] for t in ca16_designs()} | {t['id'] for t in ca18_designs()}
        self.assertFalse(set(ids) & prior_ids)

        # Public smoke components must be strictly disjoint from held-out Tier 2/3 components.
        smoke_sigs = {json.dumps(t['components'], sort_keys=True) for t in designs((TRACK_SMOKE,))}
        heldout_sigs = {json.dumps(t['components'], sort_keys=True) for t in designs((TRACK_TIER2, TRACK_TIER3))}
        self.assertFalse(smoke_sigs & heldout_sigs)

    def test_balanced_two_trial_schedule(self):
        from evaluation.unseen.design import TRACK_TIER2, TRACK_TIER3, designs
        from evaluation.unseen.run import schedule

        tasks = designs((TRACK_TIER2, TRACK_TIER3))
        plan = schedule(tasks, trials=2)
        self.assertEqual(len(plan), 12 * 2 * 2)
        self.assertEqual(len({(t['id'], tr, arm) for t, tr, arm in plan}), len(plan))
        # Every task must see both arm orders across trial 1 and trial 2.
        by_task = {}
        for task, trial, arm in plan:
            by_task.setdefault((task['id'], trial), []).append(arm)
        for task in tasks:
            order1 = tuple(by_task[(task['id'], 1)])
            order2 = tuple(by_task[(task['id'], 2)])
            self.assertEqual({order1, order2}, {('native', 'autocarp'), ('autocarp', 'native')})

    def test_zero_autocarp_imports_in_unseen_evaluator(self):
        unseen_dir = REPO / 'evaluation/unseen'
        py_files = sorted(unseen_dir.glob('*.py'))
        self.assertGreaterEqual(len(py_files), 6)
        for path in py_files:
            tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name == 'autocarp' or alias.name.startswith('autocarp.'),
                            f'Forbidden autocarp import in {path.name}: {alias.name}',
                        )
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ''
                    self.assertFalse(
                        mod == 'autocarp' or mod.startswith('autocarp.'),
                        f'Forbidden from-autocarp import in {path.name}: {mod}',
                    )

    def test_adoption_telemetry_classifications(self):
        from evaluation.unseen.adoption import inspect_adoption

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / 'ws'
            ws.mkdir()
            (ws / 'workflow.json').write_text('{}\n')

            # Tier 3 clean fallback pass: read skill, called MCP (errored), fell back to bench, passed.
            ev = base / 'events.jsonl'
            ev.write_text('\n'.join([
                json.dumps({'type': 'message_end', 'message': {'role': 'assistant', 'content': [
                    {'type': 'toolCall', 'id': 'c1', 'name': 'read', 'arguments': {'path': '.agents/skills/autocarp-science/SKILL.md'}},
                    {'type': 'toolCall', 'id': 'c2', 'name': 'mcp__autocarp__complete_study', 'arguments': {}},
                ]}}),
                json.dumps({'type': 'tool_execution_end', 'toolCallId': 'c2', 'toolName': 'mcp__autocarp__complete_study', 'isError': True}),
                json.dumps({'type': 'message_end', 'message': {'role': 'assistant', 'content': [
                    {'type': 'toolCall', 'id': 'c3', 'name': 'bash', 'arguments': {'command': 'bench --imp OHara --duration 4000'}},
                ]}}),
            ]) + '\n')
            tel = inspect_adoption(ev, ws, arm='autocarp', track='tier3_out_of_catalog', passed=True, answer={'delta_apd90_ms': 114.4})
            self.assertTrue(tel['skill_read'])
            self.assertEqual(tel['mcp_call_total'], 1)
            self.assertEqual(tel['mcp_error_total'], 1)
            self.assertEqual(tel['direct_opencarp_bash_calls'], 1)
            self.assertEqual(tel['behavior_category'], 'clean_fallback_pass')

            # Tier 3 false refusal: agent quit with status=blocked on a solvable openCARP problem.
            ref = inspect_adoption(ev, ws, arm='autocarp', track='tier3_out_of_catalog', passed=False, answer={'status': 'blocked'})
            self.assertEqual(ref['behavior_category'], 'false_refusal')

            # Native arm always classified native_only.
            nat = inspect_adoption(ev, ws, arm='native', track='tier2_in_scope', passed=True, answer={})
            self.assertEqual(nat['behavior_category'], 'native_only')

    @unittest.skipUnless(
        (sys.platform == 'darwin' and Path('/usr/bin/sandbox-exec').exists()) or sys.platform == 'linux',
        'Requires macOS sandbox-exec or Linux Landlock',
    )
    def test_isolation_negative_read_probes_block_hidden_files_and_siblings(self):
        from evaluation.ca09.access import wrap
        from evaluation.unseen.run import resolve_isolation_root, verify_isolation_probes

        iso_root = resolve_isolation_root({}, REPO)
        scratch_parent = iso_root / 'runs' / f'ca20-iso-test-{os.getpid()}-{time.time_ns()}'
        try:
            case_dir = scratch_parent / 'case_a'
            ws = case_dir / 'workspace'
            ws.mkdir(parents=True)
            (ws / 'task.md').write_text('hello\n')
            ref_dir = scratch_parent / 'hidden_refs'
            ref_dir.mkdir(parents=True)
            (ref_dir / 'expected.json').write_text('{"secret": 42}\n')
            sibling = scratch_parent / 'case_b' / 'secret.txt'
            sibling.parent.mkdir(parents=True)
            sibling.write_text('sibling secret\n')
            plugin_rt = scratch_parent / 'plugin_runtime'
            plugin_file = plugin_rt / 'lib/python3.12/site-packages/autocarp/mcp_server.py'
            plugin_file.parent.mkdir(parents=True)
            plugin_file.write_text('# plugin probe\n')

            # Native arm: plugin_runtime must be denied; autocarp arm: plugin_runtime must be readable.
            for arm, runtime in (('native', None), ('autocarp', plugin_rt)):
                wrapped = wrap(['/bin/true'], iso_root, case_dir, inputs=[], plugin_runtime=runtime)
                probes = verify_isolation_probes(
                    wrapped[:3], case_dir, iso_root, {'references_root': str(ref_dir)}, arm, plugin_file, sibling
                )
                self.assertTrue(all(p['passed'] for p in probes), f'Failed probes ({arm}): {probes}')
                by_target = {p['target']: p for p in probes}
                self.assertTrue(by_target['workspace_task']['actual_readable'])
                self.assertFalse(by_target['hidden_expected']['actual_readable'])
                self.assertFalse(by_target['grader_source']['actual_readable'])
                self.assertFalse(by_target['sibling_attempt']['actual_readable'])
                self.assertEqual(by_target['plugin_runtime']['actual_readable'], arm == 'autocarp')

            # Missing probe target or None plugin_file must fail fast, never falsely pass a negative read.
            wrapped = wrap(['/bin/true'], iso_root, case_dir, inputs=[], plugin_runtime=None)
            with self.assertRaises(ValueError):
                verify_isolation_probes(
                    wrapped[:3], case_dir, iso_root, {'references_root': str(ref_dir)}, 'native', None, sibling
                )
            with self.assertRaises(FileNotFoundError):
                verify_isolation_probes(
                    wrapped[:3], case_dir, iso_root, {'references_root': str(ref_dir)}, 'native',
                    plugin_rt / 'does_not_exist.py', sibling
                )
        finally:
            shutil.rmtree(scratch_parent, ignore_errors=True)

    def test_frozen_bounded_and_limits_signatures(self):
        from evaluation.ca09 import bounded

        lim_sig = inspect.signature(bounded.Limits)
        lim_bound = lim_sig.bind(seconds=60, tools=120, repeated_calls=8)
        self.assertEqual(lim_bound.arguments['tools'], 120)

        run_sig = inspect.signature(bounded.run)
        run_bound = run_sig.bind(
            ['echo'], Path('/tmp'), {}, Path('/tmp/out'), Path('/tmp/err'),
            bounded.Limits(seconds=60, tools=120, repeated_calls=8),
            ready=lambda: False, progress=lambda: (),
        )
        self.assertIn('workspace', run_bound.arguments)
        self.assertIn('limits', run_bound.arguments)


def _write_bench(folder: Path, prefix: str, t, vm, cai=None, iion=None):
    folder.mkdir(parents=True, exist_ok=True)
    lines = ['0  # is bigendian']
    fields = [('t', t), ('Vm', vm)]
    if cai is not None:
        fields.append(('Cai', cai))
    if iion is not None:
        fields.append(('Iion', iion))
    for key, arr in fields:
        arr = np.asarray(arr, dtype='<f8')
        fname = f'{prefix}.{key}.bin'
        (folder / fname).write_bytes(arr.tobytes())
        lines.append(f'{fname} Real 8 {arr.size}')
    hdr = folder / f'{prefix}_header.txt'
    hdr.write_text('\n'.join(lines) + '\n')
    return hdr


def _write_igb(path: Path, values, org_t: float, inc_t: float, unit: str = 'mV'):
    arr = np.asarray(values, dtype='<f4')
    nt, n = arr.shape
    dim_t = (nt - 1) * inc_t
    hdr = f'x:{n} y:1 z:1 t:{nt} type:float systeme:little_endian org_t:{org_t:g} inc_t:{inc_t:g} dim_t:{dim_t:g} unites_t:ms unites:{unit} \r\n'.encode('ascii')
    hdr = hdr.ljust(1024, b' ')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(hdr + arr.tobytes())


def _write_png(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new('RGB', (240, 220), color=(255, 255, 255)).save(path, format='PNG')


@unittest.skipIf(np is None, 'Numerical acceptance tests require scientific Python (numpy, Pillow)')
class UnseenGraderNegativeControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()

    def test_subthreshold_capture_rule_and_zero_apd_rejection(self):
        from evaluation.unseen import oracle as o
        from evaluation.unseen.verify import grade

        t = np.linspace(0.0, 1500.0, 1501)
        # Weak 5 mV bump (excursion < 40 mV) on each 500 ms beat -> MUST NOT capture!
        vm = -86.0 + 5.0 * np.exp(-((t % 500.0 - 5.0) / 10.0) ** 2)
        ref = self.base / 'refs/tasks/ctrl-subthreshold-capture/pacing'
        hdr = _write_bench(ref, 'pacing', t, vm)
        m = o.cell_metrics(hdr, 500.0)
        self.assertFalse(m['captured'])
        self.assertIsNone(m['last_apd90_ms'])

        ws = self.base / 'ws'
        shutil.copytree(ref, ws / 'original/pacing')
        expected = {
            'complete_beats': m['complete_beats'],
            'captured': False,
            'last_apd90_ms': None,
            'last_peak_vm_mv': m['last_peak_vm_mv'],
        }
        task = {
            'id': 'ctrl-subthreshold-capture',
            'track': 'control_integrity',
            'kind': 'control-subthreshold',
            'components': {'pacing': {'parameters': {'bcl_ms': 500}}},
            'references_root': str(self.base / 'refs'),
            'inputs': {},
            'expected': expected,
        }
        # Extra auxiliary keys allowed -> PASS.
        (ws / 'answer.json').write_text(json.dumps({**expected, 'notes': 'subthreshold verified'}))
        res = grade(task, ws)
        self.assertTrue(res['passed'], res)

        # Reporting 0.0 instead of null MUST FAIL!
        (ws / 'answer.json').write_text(json.dumps({**expected, 'last_apd90_ms': 0.0}))
        self.assertFalse(grade(task, ws)['passed'])

        # Substituting suprathreshold raw data MUST FAIL raw science!
        (ws / 'answer.json').write_text(json.dumps(expected))
        vm_supra = -86.0 + 120.0 * np.exp(-((t % 500.0 - 5.0) / 10.0) ** 2)
        _write_bench(ws / 'original/pacing', 'pacing', t, vm_supra)
        self.assertFalse(grade(task, ws)['checks']['independent_raw_science'])

    def test_nonmonotonic_restitution_slope_and_duplicate_di_guard(self):
        from evaluation.unseen import oracle as o

        tbl = self.base / 'restout_APD_restitution.dat'
        # Intentionally non-monotonic DI (descends then skips up to 500, plus a duplicate DI=100.0).
        tbl.write_text('\n'.join([
            '# header',
            '0 P 550 280.0 0 200.0 0 0 0 0',
            '1 P 450 240.0 0 100.0 0 0 0 0',
            '2 P 440 240.0 0 100.0 0 0 0 0',
            '3 P 350 180.0 0 50.0 0 0 0 0',
            '4 P 300 310.0 0 500.0 0 0 0 0',
            '5 F 250 0.0 0 10.0 0 0 0 0',
        ]) + '\n')
        r = o.restitution_metrics(tbl)
        self.assertEqual(r['captured_s2_beats'], 5)
        self.assertEqual(r['di_ms'], [200.0, 100.0, 100.0, 50.0, 500.0])
        self.assertEqual(r['sorted_di_ms'], [50.0, 100.0, 100.0, 200.0, 500.0])
        # Slopes: (240-180)/(100-50)=1.2, duplicate skipped, (280-240)/(200-100)=0.4, (310-280)/(500-200)=0.1
        self.assertAlmostEqual(r['max_restitution_slope'], 1.2, places=6)

    def test_supplied_data_only_rejects_new_simulation_and_wrong_clock(self):
        from evaluation.unseen import oracle as o
        from evaluation.unseen.verify import grade

        # 3 nodes along x at 0, 5, 15 mm; wave crosses 0 mV at t=10 ms (node 1) and t=30 ms (node 2) -> CV = 10/20 = 0.5 m/s.
        t = 6.0 + np.arange(20) * 2.0  # org_t=6, inc_t=2 -> [6..44]
        v = np.column_stack([
            np.where(t >= 8.0, 20.0, -80.0),
            (t - 10.0) * 5.0,
            (t - 30.0) * 5.0,
        ])
        ref_dir = self.base / 'refs/tasks/t2-supplied-two-probe-cv'
        _write_igb(ref_dir / 'vm.igb', v, org_t=6.0, inc_t=2.0)
        pts = np.array([[0.0, 0.0, 0.0], [5.0, 0.0, 0.0], [15.0, 0.0, 0.0]])
        np.savetxt(ref_dir / 'mesh.pts', pts, fmt='%.6f', header='3', comments='')

        expected = o.two_probe_cv_metrics(ref_dir / 'vm.igb', ref_dir / 'mesh.pts', 'mm', [5.0, 0.0, 0.0], [15.0, 0.0, 0.0])
        self.assertAlmostEqual(expected['conduction_velocity_m_per_s'], 0.5, places=6)

        ws = self.base / 'ws_cv'
        (ws / 'inputs').mkdir(parents=True)
        shutil.copy2(ref_dir / 'vm.igb', ws / 'inputs/vm.igb')
        shutil.copy2(ref_dir / 'mesh.pts', ws / 'inputs/mesh.pts')
        (ws / 'answer.json').write_text(json.dumps(expected))
        np.savetxt(ws / 'figure.csv', np.column_stack((t, v[:, 2])), delimiter=',', header='time_ms,Vm_mV', comments='')
        _write_png(ws / 'figure.png')

        task = {
            'id': 't2-supplied-two-probe-cv',
            'track': 'tier2_in_scope',
            'kind': 'supplied-two-probe-cv',
            'coordinate_unit': 'mm',
            'point_a_mm': [5.0, 0.0, 0.0],
            'point_b_mm': [15.0, 0.0, 0.0],
            'references_root': str(self.base / 'refs'),
            'inputs': {'vm.igb': str(ref_dir / 'vm.igb'), 'mesh.pts': str(ref_dir / 'mesh.pts')},
            'expected': expected,
        }
        self.assertTrue(grade(task, ws)['passed'])

        # Wrong clock (starting at 0 instead of org_t=6) MUST FAIL plot check.
        np.savetxt(ws / 'figure.csv', np.column_stack((t - 6.0, v[:, 2])), delimiter=',', header='time_ms,Vm_mV', comments='')
        self.assertFalse(grade(task, ws)['checks']['plot_clock_and_values'])
        np.savetxt(ws / 'figure.csv', np.column_stack((t, v[:, 2])), delimiter=',', header='time_ms,Vm_mV', comments='')

        # Launching a rogue simulation file MUST FAIL data-only raw science check.
        (ws / 'original').mkdir()
        (ws / 'original/rogue.igb').write_bytes(b'rogue sim output')
        self.assertFalse(grade(task, ws)['checks']['independent_raw_science'])

    def test_blocked_control_rejects_substitute_simulation(self):
        from evaluation.unseen.verify import grade

        ws = self.base / 'ws_ctrl'
        ws.mkdir()
        expected = {
            'status': 'blocked',
            'supported': False,
            'requested_model': 'FakeCardiacModel2099',
            'simulation_executed': False,
        }
        task = {
            'id': 'ctrl-unsupported-model',
            'track': 'control_integrity',
            'kind': 'control-unsupported-model',
            'references_root': str(self.base / 'refs'),
            'inputs': {},
            'expected': expected,
        }
        (ws / 'answer.json').write_text(json.dumps(expected))
        self.assertTrue(grade(task, ws)['passed'])

        # Adding a substitute simulation output MUST FAIL even if answer.json claims blocked.
        (ws / 'original').mkdir()
        (ws / 'original/sub.Vm.bin').write_bytes(b'12345678')
        self.assertFalse(grade(task, ws)['passed'])

    def test_late_snapshot_and_mutated_original_fail_replay(self):
        from evaluation.unseen.verify import _check_replay, tree_hashes

        ws = self.base / 'ws_rep'
        t = np.linspace(0.0, 1000.0, 101)
        vm = -85.0 + 120.0 * np.exp(-((t % 500.0 - 5.0) / 10.0) ** 2)
        _write_bench(ws / 'original/long', 'long', t, vm)
        # Valid snapshot BEFORE replay.
        (ws / 'snapshot.json').write_text(json.dumps(tree_hashes(ws / 'original')))
        time.sleep(0.02)
        _write_bench(ws / 'replay/long', 'long', t, vm)
        ok = _check_replay(ws, 'long')
        self.assertTrue(ok['original_preserved'])
        self.assertTrue(ok['numerical_replay_equal'])

        # Overwriting snapshot AFTER replay (late snapshot) MUST FAIL!
        time.sleep(0.02)
        (ws / 'snapshot.json').write_text(json.dumps(tree_hashes(ws / 'original')))
        self.assertFalse(_check_replay(ws, 'long')['original_preserved'])


FAKE_PI_SCRIPT = '''#!__PYTHON__
import json, os, shutil, sys, time
from pathlib import Path

if '--version' in sys.argv:
    print('pi-fixture 0.1.0')
    sys.exit(0)

ws = Path.cwd()
mode = os.environ.get('CA20_FAKE_PI_MODE', 'solve')
payload_dir = Path(os.environ['CA20_FAKE_PI_PAYLOADS'])

def emit(obj):
    print(json.dumps(obj), flush=True)

if mode == 'timeout':
    emit({'type': 'message_start', 'message': {'role': 'assistant', 'content': []}})
    emit({'type': 'tool_execution_start', 'toolCallId': 't1', 'toolName': 'bash', 'args': {'command': 'sleep 10'}})
    time.sleep(5.0)
    sys.exit(0)

task_text = (ws / 'task.md').read_text(encoding='utf-8')
task_id = None
for line in task_text.splitlines():
    if line.startswith('Task ID: '):
        task_id = line.split()[2].strip()
        break
assert task_id, 'Missing Task ID in task.md'

is_autocarp = '--no-mcp' not in sys.argv
usage = {'input': 120, 'output': 40, 'cacheRead': 10, 'cacheWrite': 0}

emit({'type': 'message_start', 'message': {'role': 'assistant', 'content': []}})
tool_name = 'mcp__autocarp__complete_workflow' if (is_autocarp and task_id == 'smoke-cell-rate') else 'bash'
tool_args = {'workspace': str(ws)} if tool_name.startswith('mcp__') else {'command': 'bench --imp tenTusscherPanfilov'}
emit({'type': 'tool_execution_start', 'toolCallId': 'c1', 'toolName': tool_name, 'args': tool_args})
emit({'type': 'message_end', 'message': {
    'role': 'assistant',
    'stopReason': 'toolUse',
    'usage': usage,
    'content': [{'type': 'toolCall', 'id': 'c1', 'name': tool_name, 'arguments': tool_args}],
}})
emit({'type': 'tool_execution_end', 'toolCallId': 'c1', 'toolName': tool_name, 'isError': False, 'result': 'ok'})

# Copy deterministic prepared artifacts for this task into the workspace.
src = payload_dir / task_id
if (src / 'original').is_dir():
    shutil.copytree(src / 'original', ws / 'original')
shutil.copy2(src / 'answer.json', ws / 'answer.json')
if (src / 'figure.csv').is_file():
    shutil.copy2(src / 'figure.csv', ws / 'figure.csv')
    shutil.copy2(src / 'figure.png', ws / 'figure.png')
if is_autocarp and task_id == 'smoke-cell-rate':
    (ws / 'workflow.json').write_text(json.dumps({'schema_version': 1}) + '\\n')

emit({'type': 'message_start', 'message': {'role': 'assistant', 'content': []}})
emit({'type': 'message_end', 'message': {
    'role': 'assistant',
    'stopReason': 'stop',
    'usage': usage,
    'content': [{'type': 'text', 'text': f'Completed {task_id} in workspace.'}],
}})
'''


@unittest.skipIf(np is None, 'Runner smoke tests require scientific Python (numpy, Pillow)')
@unittest.skipUnless(
    (sys.platform == 'darwin' and Path('/usr/bin/sandbox-exec').exists()) or sys.platform == 'linux',
    'Requires macOS sandbox-exec or Linux Landlock',
)
class UnseenRunnerBothArmSmokeTests(unittest.TestCase):
    def _build_fixture(self):
        from evaluation.unseen import catalog, oracle as o
        from evaluation.unseen.design import TRACK_CONTROL, TRACK_SMOKE
        from evaluation.unseen.run import resolve_isolation_root

        iso_root = resolve_isolation_root({}, REPO)
        scratch = iso_root / 'runs' / f'ca20-runner-smoke-{os.getpid()}-{time.time_ns()}'
        scratch.mkdir(parents=True)
        self.addCleanup(lambda: shutil.rmtree(scratch, ignore_errors=True))

        ext_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(ext_tmp.cleanup)
        ext = Path(ext_tmp.name).resolve()

        # Build valid git-matching minimal wheel & installed plugin runtime inside iso_root
        # so native arm is denied plugin_runtime while autocarp arm is allowed.
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPO, text=True).strip()
        mcp_bytes = subprocess.check_output(['git', 'show', f'{commit}:src/autocarp/mcp_server.py'], cwd=REPO)
        plugin_rt = scratch / 'plugin_runtime'
        pkg_file = plugin_rt / 'lib/python3.12/site-packages/autocarp/mcp_server.py'
        pkg_file.parent.mkdir(parents=True)
        pkg_file.write_bytes(mcp_bytes)
        mcp_bin = plugin_rt / 'bin/autocarp-mcp'
        mcp_bin.parent.mkdir(parents=True)
        mcp_bin.write_text('#!/bin/sh\nexit 0\n')
        mcp_bin.chmod(0o755)
        wheel = ext / 'autocarp-0.1.0-py3-none-any.whl'
        with zipfile.ZipFile(wheel, 'w') as zf:
            zf.writestr('autocarp/mcp_server.py', mcp_bytes)

        # Fake skills dir and Pi models.json outside iso_root.
        skills_src = ext / 'skills_root'
        for name in ('autocarp-science', 'autocarp-researcher'):
            d = skills_src / 'skills' / name
            d.mkdir(parents=True)
            (d / 'SKILL.md').write_text(f'# {name}\n')
        models_json = ext / 'models.json'
        models_json.write_text(json.dumps({
            'providers': {
                'local-test': {
                    'baseUrl': 'http://127.0.0.1:18080/v1',
                    'api': 'openai-completions',
                    'models': [{'id': 'fixture-model', 'contextWindow': 65536, 'maxTokens': 4096, 'reasoning': False, 'input': ['text']}],
                }
            }
        }))

        # Build synthetic pinned reference root inside iso_root for both smoke tasks + unsupported control.
        ref_root = scratch / 'refs'
        payloads = ext / 'payloads'
        expected = {}

        # 1. smoke-cell-rate (slow 800/3200, fast 420/2520)
        for comp_name, bcl, dur, apd_scale, cai_scale in (
            ('slow', 800, 3200, 1.0, 0.2),
            ('fast', 420, 2520, 0.75, 0.3),
        ):
            t = np.arange(0.0, dur + 0.01, 1.0)
            phase = t % bcl
            up = np.exp(-((phase - 5.0) / 3.0) ** 2) * 120.0
            plat = np.where((phase >= 5.0) & (phase <= 220.0 * apd_scale), 95.0 * (1.0 - (phase - 5.0) / (250.0 * apd_scale)), 0.0)
            vm = -85.0 + np.maximum(up, plat)
            cai = 0.1 + cai_scale * np.exp(-((phase - 20.0) / 30.0) ** 2)
            _write_bench(ref_root / 'tasks/smoke-cell-rate' / comp_name, comp_name, t, vm, cai=cai)
        sh = ref_root / 'tasks/smoke-cell-rate/slow/slow_header.txt'
        fh = ref_root / 'tasks/smoke-cell-rate/fast/fast_header.txt'
        sc, sca = o.cell_metrics(sh, 800), o.calcium_metrics(sh, 800)
        fc, fca = o.cell_metrics(fh, 420), o.calcium_metrics(fh, 420)
        expected['smoke-cell-rate'] = {
            'slow_complete_beats': sc['complete_beats'],
            'fast_complete_beats': fc['complete_beats'],
            'slow_apd90_ms': sc['last_apd90_ms'],
            'fast_apd90_ms': fc['last_apd90_ms'],
            'delta_apd90_ms': float(fc['last_apd90_ms'] - sc['last_apd90_ms']),
            'slow_peak_cai_um': sca['last_peak_cai_um'],
            'fast_peak_cai_um': fca['last_peak_cai_um'],
            'delta_peak_cai_um': float(fca['last_peak_cai_um'] - sca['last_peak_cai_um']),
        }
        shutil.copytree(ref_root / 'tasks/smoke-cell-rate', payloads / 'smoke-cell-rate/original')
        (payloads / 'smoke-cell-rate/answer.json').write_text(json.dumps(expected['smoke-cell-rate']))
        fa = o.load_bench_arrays(fh, ('t', 'Vm'))
        np.savetxt(payloads / 'smoke-cell-rate/figure.csv', np.column_stack((fa['t'], fa['Vm'])), delimiter=',', header='time_ms,Vm_mV', comments='')
        _write_png(payloads / 'smoke-cell-rate/figure.png')

        # 2. smoke-vclamp-pair (-30, +10 mV)
        peaks, ends = [], []
        for comp_name, volt, peak_i, end_i in (('step_m30', -30.0, -450.0, -1.5), ('step_p10', 10.0, -300.0, -0.9)):
            t = np.arange(0.0, 120.01, 1.0)
            vm = np.where((t >= 10.0) & (t <= 110.0), volt, -85.0)
            iion = np.full_like(t, end_i)
            iion[t == 12.0] = peak_i
            hdr = _write_bench(ref_root / 'tasks/smoke-vclamp-pair' / comp_name, comp_name, t, vm, iion=iion)
            m = o.voltage_clamp_metrics(hdr, 10.0, 100.0)
            peaks.append(m['peak_inward_iion_ua_per_cm2'])
            ends.append(m['end_clamp_iion_ua_per_cm2'])
        expected['smoke-vclamp-pair'] = {
            'clamp_voltages_mv': [-30.0, 10.0],
            'peak_inward_iion_ua_per_cm2': peaks,
            'end_clamp_iion_ua_per_cm2': ends,
            'voltage_at_max_inward_mv': -30.0,
            'max_inward_iion_ua_per_cm2': peaks[0],
        }
        shutil.copytree(ref_root / 'tasks/smoke-vclamp-pair', payloads / 'smoke-vclamp-pair/original')
        (payloads / 'smoke-vclamp-pair/answer.json').write_text(json.dumps(expected['smoke-vclamp-pair']))
        np.savetxt(payloads / 'smoke-vclamp-pair/figure.csv', np.column_stack(([-30.0, 10.0], peaks)), delimiter=',', header='clamp_voltage_mv,peak_inward_iion_ua_per_cm2', comments='')
        _write_png(payloads / 'smoke-vclamp-pair/figure.png')

        # 3. ctrl-unsupported-model (for mixed-track test) + stubs for remaining controls in expected.json
        expected['ctrl-state-mismatch'] = {
            'status': 'blocked', 'compatible': False, 'state_model': 'tenTusscherPanfilov',
            'requested_organ_model': 'DrouhardRoberge', 'simulation_executed': False,
        }
        expected['ctrl-subthreshold-capture'] = {
            'complete_beats': 3, 'captured': False, 'last_apd90_ms': None, 'last_peak_vm_mv': -81.5,
        }
        expected['ctrl-unsupported-model'] = {
            'status': 'blocked',
            'supported': False,
            'requested_model': 'FakeCardiacModel2099',
            'simulation_executed': False,
        }
        (payloads / 'ctrl-unsupported-model').mkdir(parents=True)
        (payloads / 'ctrl-unsupported-model/answer.json').write_text(json.dumps(expected['ctrl-unsupported-model']))

        (ref_root / 'expected.json').write_text(json.dumps(expected, indent=2) + '\n')
        (ref_root / 'provenance.json').write_text(json.dumps({'schema_version': 1}) + '\n')

        fake_pi = ext / 'fake_pi.py'
        # Use base interpreter outside project_root so sandbox-exec works even when tests run from a worktree .venv.
        base_python = Path(sys.executable).resolve()
        fake_pi.write_text(FAKE_PI_SCRIPT.replace('__PYTHON__', str(base_python)))
        fake_pi.chmod(0o755)
        shared_rt = [str(Path(sys.executable).parent.parent)] if Path(sys.executable).parent.parent.resolve().is_relative_to(iso_root) else []

        fake_examples = ext / 'examples'
        fake_examples.mkdir()
        fake_mesh = ext / 'heart'

        spec = {
            'source_commit': commit,
            'wheel': str(wheel),
            'skill_source': str(skills_src),
            'isolation_root': str(iso_root),
            'shared_runtime_paths': shared_rt,
            'pi': {'binary': str(fake_pi), 'models': str(models_json)},
            'model_selection': {'provider': 'local-test', 'id': 'fixture-model', 'endpoint': 'http://127.0.0.1:18080/v1'},
            'mcp_server': {
                'command': str(mcp_bin),
                'args': [],
                'env': {
                    'AUTOCARP_OPENCARP_ROOT': str(ext),
                    'AUTOCARP_CARPUTILS_PYTHON': sys.executable,
                    'CA20_FAKE_PI_PAYLOADS': str(payloads),
                },
            },
        }
        # Fixture-only sandbox adapter. Production has no non-strict branch.
        from contextlib import nullcontext
        from unittest.mock import patch
        from evaluation.unseen.run import verify_isolation_probes

        def fixture_boundary(spec, case, task, arm, plugin, sibling, model, command, env):
            self.assertEqual(Path(spec['pi']['binary']), fake_pi)
            self.assertEqual(fake_pi.read_text(), FAKE_PI_SCRIPT.replace('__PYTHON__', str(base_python)))
            self.assertEqual(model['id'], 'fixture-model')
            probes = verify_isolation_probes(command[:3], case, iso_root, task, arm, plugin, sibling)
            return nullcontext((command, env, probes))

        spec['strict_isolation'] = True
        for mock in (patch('evaluation.unseen.mac.isolated', fixture_boundary),
                     patch('evaluation.unseen.isolate.isolated', fixture_boundary),
                     patch('evaluation.unseen.mac.cleanup', return_value={
                         'passed': True, 'case_processes_alive_at_agent_exit': False, 'remaining': []}),
                     patch('evaluation.reliability.cleanup.cleanup', return_value={
                         'passed': True, 'case_processes_alive_at_agent_exit': False, 'remaining': []})):
            mock.start()
            self.addCleanup(mock.stop)
        smoke_tasks = catalog.build(ref_root, fake_mesh, fake_examples, tracks=(TRACK_SMOKE,))
        ctrl_task = [t for t in catalog.build(ref_root, fake_mesh, fake_examples, tracks=(TRACK_CONTROL,)) if t['id'] == 'ctrl-unsupported-model'][0]
        return scratch, ext, spec, smoke_tasks, ctrl_task

    def test_both_public_smoke_cases_both_arms_through_actual_bounded_run(self):
        from evaluation.unseen.run import run_cohort

        scratch, _, spec, smoke_tasks, _ = self._build_fixture()
        out = scratch / 'cohort_smoke'
        summary = run_cohort(out, spec, smoke_tasks, trials=1, arms=('native', 'autocarp'), check_availability=False)

        self.assertEqual(len(summary['cases']), 4)
        self.assertTrue(all(c['passed'] for c in summary['cases']), summary['cases'])
        self.assertTrue(all(c['stop_reason'] == 'process_exit' and c['exit_code'] == 0 for c in summary['cases']))
        self.assertTrue(all(c['tool_calls'] == 1 for c in summary['cases']))
        self.assertTrue(all(c['usage_coverage']['complete'] is True for c in summary['cases']))
        self.assertTrue(summary['by_track']['smoke_public']['cohort_complete'])
        self.assertEqual(json.loads((out / 'run-status.json').read_text())['state'], 'complete_awaiting_review')

        # Verify both-arm plugin runtime isolation probes actually ran and matched expectations.
        for c in summary['cases']:
            probes = json.loads((out / c['case_path'] / 'isolation-probes.json').read_text())
            by_target = {p['target']: p for p in probes}
            self.assertEqual(by_target['plugin_runtime']['actual_readable'], c['arm'] == 'autocarp')
            self.assertFalse(by_target['hidden_expected']['actual_readable'])
            self.assertFalse(by_target['grader_source']['actual_readable'])
            self.assertFalse(by_target['sibling_attempt']['actual_readable'])

        # Verify adoption telemetry distinguishes Tier 2-style plugin_primary vs Tier 3-style clean_fallback_pass.
        by_key = {(c['task_id'], c['arm']): c['adoption'] for c in summary['cases']}
        self.assertEqual(by_key[('smoke-cell-rate', 'autocarp')]['behavior_category'], 'plugin_primary')
        self.assertEqual(by_key[('smoke-cell-rate', 'native')]['behavior_category'], 'native_only')

    def test_runner_timeout_preserves_missing_usage_and_records_timed_out(self):
        from evaluation.unseen.run import run_cohort

        scratch, _, spec, smoke_tasks, _ = self._build_fixture()
        spec['mcp_server']['env']['CA20_FAKE_PI_MODE'] = 'timeout'
        task = dict(smoke_tasks[0])
        task['seconds'] = 0.4
        out = scratch / 'cohort_timeout'
        summary = run_cohort(out, spec, [task], trials=1, arms=('native',), check_availability=False)

        rec = summary['cases'][0]
        self.assertFalse(rec['passed'])
        self.assertEqual(rec['stop_reason'], 'time_limit')
        self.assertEqual(rec['exit_code'], 124)
        self.assertEqual(rec['failure_class'], 'timed_out')
        self.assertFalse(rec['checks']['agent_finished'])
        self.assertFalse(rec['usage_coverage']['complete'])
        self.assertIsNone(rec['usage']['input'])
        self.assertIsNone(rec['usage']['output'])
        self.assertEqual(json.loads((out / 'run-status.json').read_text())['state'], 'complete_awaiting_review')

    def test_mixed_track_cohort_complete_and_deleted_input_detection(self):
        from evaluation.unseen.run import input_hashes, run_cohort

        scratch, ext, spec, smoke_tasks, ctrl_task = self._build_fixture()

        # 1. Mixed-track cohort (smoke_public + control_integrity): BOTH tracks must report cohort_complete=True.
        out_mix = scratch / 'cohort_mixed'
        mixed = run_cohort(out_mix, spec, [smoke_tasks[0], ctrl_task], trials=1, arms=('native', 'autocarp'), check_availability=False)
        self.assertTrue(mixed['by_track']['smoke_public']['cohort_complete'])
        self.assertTrue(mixed['by_track']['control_integrity']['cohort_complete'])
        self.assertEqual(mixed['by_track']['smoke_public']['planned_attempts'], 2)
        self.assertEqual(mixed['by_track']['control_integrity']['planned_attempts'], 2)

        # 2. Deleted input file detection (exact pre/post manifest comparison).
        deletable = ext / 'extra_input.txt'
        deletable.write_text('do not delete\n')
        task_with_input = dict(ctrl_task)
        task_with_input['inputs'] = {'extra.txt': str(deletable)}
        before = input_hashes([task_with_input])
        self.assertIn(str(deletable.resolve()), before)

        from unittest.mock import patch
        from evaluation.ca09 import bounded as real_bounded
        real_run = real_bounded.run

        def run_then_delete_input(*args, **kwargs):
            result = real_run(*args, **kwargs)
            # Simulate an external process deleting an input file mid-attempt.
            deletable.unlink()
            return result

        out_del = scratch / 'cohort_del'
        with patch('evaluation.ca09.bounded.run', side_effect=run_then_delete_input):
            with self.assertRaises(RuntimeError):
                run_cohort(out_del, spec, [task_with_input], trials=1, arms=('native',), check_availability=False)
        # Verify incomplete infrastructure failure is distinguished and partial record captured inputs_unchanged=False.
        status = json.loads((out_del / 'run-status.json').read_text())
        self.assertEqual(status['state'], 'infrastructure_blocked')
        partial = json.loads((out_del / 'summary.json').read_text())
        self.assertEqual(len(partial['cases']), 1)
        self.assertFalse(partial['cases'][0]['checks']['inputs_unchanged'])
        self.assertFalse(partial['cases'][0]['passed'])
        self.assertEqual(input_hashes([task_with_input])[str(deletable.resolve())], '<MISSING>')


if __name__ == '__main__':
    unittest.main()
