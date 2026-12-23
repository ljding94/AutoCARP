"""Failure-sensitive tests for the CA-20 unseen scientific benchmark suite."""
from __future__ import annotations

import ast
from collections import Counter
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import time
import unittest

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

    @unittest.skipUnless(sys.platform == 'darwin' and Path('/usr/bin/sandbox-exec').exists(), 'macOS sandbox-exec probe')
    def test_isolation_negative_read_probes_block_hidden_files_and_siblings(self):
        from evaluation.ca09.access import wrap
        from evaluation.unseen.run import verify_isolation_probes

        scratch_parent = REPO / 'runs' / f'ca20-iso-test-{os.getpid()}-{time.time_ns()}'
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

            wrapped = wrap(['/bin/true'], REPO, case_dir, inputs=[], plugin_runtime=None)
            probes = verify_isolation_probes(
                wrapped[:3], case_dir, REPO, {'references_root': str(ref_dir)}, 'native', None, sibling
            )
            self.assertTrue(all(p['passed'] for p in probes), f'Failed probes: {probes}')
            by_target = {p['target']: p for p in probes}
            self.assertTrue(by_target['workspace_task']['actual_readable'])
            self.assertFalse(by_target['hidden_expected']['actual_readable'])
            self.assertFalse(by_target['grader_source']['actual_readable'])
            self.assertFalse(by_target['sibling_attempt']['actual_readable'])
        finally:
            shutil.rmtree(scratch_parent, ignore_errors=True)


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


import os  # noqa: E402

if __name__ == '__main__':
    unittest.main()
