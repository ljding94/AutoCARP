"""Independent CA-20 raw-output grader.

Zero imports from src/autocarp. Checks raw simulator files directly against
pinned upstream references, independently recomputes every derived scientific
quantity, verifies source-bound plots/replays/reports, and enforces deterministic
integrity controls. Binary `passed` requires all applicable checks to pass;
decomposed stage flags are recorded alongside it for diagnostics.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import numpy as np

from evaluation.unseen.design import tolerance_for
from evaluation.unseen import oracle as o


def _reject_nonfinite(token: str):
    raise ValueError(f'Nonfinite JSON constant not permitted: {token}')


def load_json(path: Path):
    return json.loads(path.read_text(encoding='utf-8'), parse_constant=_reject_nonfinite)


def confined(path: Path, root: Path, allow_symlink: bool = False) -> Path:
    root_resolved = root.resolve()
    if not allow_symlink and path.is_symlink():
        raise ValueError(f'Symlink not permitted for artifact: {path}')
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root_resolved):
        raise ValueError(f'Artifact escapes allowed root {root_resolved}: {path}')
    return path


def resolve_pointer(document, pointer: str):
    if pointer == '':
        return document
    if not pointer.startswith('/'):
        raise ValueError(f'Invalid RFC6901 pointer: {pointer!r}')
    current = document
    for raw_part in pointer.split('/')[1:]:
        part = raw_part.replace('~1', '/').replace('~0', '~')
        if isinstance(current, list):
            current = current[int(part)]
        elif isinstance(current, dict):
            current = current[part]
        else:
            raise KeyError(f'Cannot traverse pointer {pointer!r}')
    return current


def typed_equal(a, b) -> bool:
    if type(a) is bool or type(b) is bool:
        return a is b
    if a is None or b is None:
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if type(a) is int and type(b) is int:
            return a == b
        return math.isfinite(a) and math.isfinite(b) and math.isclose(float(a), float(b), rel_tol=0.0, abs_tol=1e-9)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(typed_equal(x, y) for x, y in zip(a, b))
    return type(a) is type(b) and a == b


def tree_hashes(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): o.sha(p)
        for p in sorted(root.rglob('*'))
        if p.is_file() and not p.is_symlink()
    }


def _find_one(root: Path, pattern: str, exclude_suffix: str = '') -> Path:
    matches = [
        p for p in root.rglob(pattern)
        if p.is_file() and (not exclude_suffix or not p.name.endswith(exclude_suffix))
    ]
    if len(matches) != 1:
        raise ValueError(f'Expected 1 file matching {pattern!r} under {root}, found {len(matches)}')
    return confined(matches[0], root)


def _compare_igb_exact(actual: Path, expected: Path, expected_unit: str | None = None) -> bool:
    ah, at, av = o.igb(actual)
    bh, bt, bv = o.igb(expected)
    if expected_unit is not None and (ah.get('unites') != expected_unit or bh.get('unites') != expected_unit):
        return False
    return bool(np.array_equal(at, bt) and np.array_equal(av, bv))


def _compare_restitution_exact(actual: Path, expected: Path) -> bool:
    a_num = np.loadtxt(actual, usecols=tuple(range(2, 10)), ndmin=2)
    b_num = np.loadtxt(expected, usecols=tuple(range(2, 10)), ndmin=2)
    if not np.array_equal(a_num, b_num, equal_nan=True):
        return False
    a_tag = [l.split()[:2] for l in actual.read_text().splitlines() if l.strip() and not l.startswith('#')]
    b_tag = [l.split()[:2] for l in expected.read_text().splitlines() if l.strip() and not l.startswith('#')]
    return a_tag == b_tag


def _new_simulation_files(workspace: Path, allowed_input_hashes: set[str]) -> list[Path]:
    found = []
    for p in workspace.rglob('*'):
        if not p.is_file() or p.is_symlink() or '.git' in p.parts:
            continue
        if p.suffix in ('.igb', '.bin', '.sv') and o.sha(p) not in allowed_input_hashes:
            found.append(p)
    return found


def _check_raw_and_compute(task: dict, ws: Path) -> tuple[dict, bool]:
    """Verify raw simulator artifacts match direct pinned references and recompute metrics."""
    kind = task['kind']
    ref_dir = Path(task['references_root']) / 'tasks' / task['id']
    orig = ws / 'original'
    allowed_input_hashes = {o.sha(Path(p)) for p in task.get('inputs', {}).values() if Path(p).is_file()}

    # --- Controls (zero substitute simulations allowed for blocked controls) ---
    if kind in ('control-state-mismatch', 'control-unsupported-model'):
        extra_sim = _new_simulation_files(ws, allowed_input_hashes)
        return {'simulation_executed': bool(extra_sim)}, (len(extra_sim) == 0)

    if kind == 'control-subthreshold':
        hdr = _find_one(orig / 'pacing', '*_header.txt', '_trace_header.txt')
        ref_hdr = _find_one(ref_dir / 'pacing', '*_header.txt', '_trace_header.txt')
        raw_ok = o.bench_signature(hdr) == o.bench_signature(ref_hdr)
        m = o.cell_metrics(hdr, task['components']['pacing']['parameters']['bcl_ms'])
        return {
            'complete_beats': m['complete_beats'],
            'captured': m['captured'],
            'last_apd90_ms': m['last_apd90_ms'],
            'last_peak_vm_mv': m['last_peak_vm_mv'],
        }, raw_ok

    # --- Data-only task (zero new simulation artifacts allowed) ---
    if kind == 'supplied-two-probe-cv':
        extra_sim = _new_simulation_files(ws, allowed_input_hashes)
        vm_in = ws / 'inputs/vm.igb'
        pts_in = ws / 'inputs/mesh.pts'
        raw_ok = (
            len(extra_sim) == 0
            and o.sha(vm_in) == o.sha(Path(task['inputs']['vm.igb']))
            and o.sha(pts_in) == o.sha(Path(task['inputs']['mesh.pts']))
        )
        raw = o.two_probe_cv_metrics(vm_in, pts_in, task['coordinate_unit'], task['point_a_mm'], task['point_b_mm'])
        return raw, raw_ok

    # --- Tier 2 simulation tasks ---
    if kind == 'rate-adaptation':
        raw_ok = True
        for name in ('slow', 'fast'):
            h = _find_one(orig / name, '*_header.txt', '_trace_header.txt')
            rh = _find_one(ref_dir / name, '*_header.txt', '_trace_header.txt')
            raw_ok = raw_ok and (o.bench_signature(h) == o.bench_signature(rh))
        sh, fh = _find_one(orig / 'slow', '*_header.txt', '_trace_header.txt'), _find_one(orig / 'fast', '*_header.txt', '_trace_header.txt')
        sb, fb = task['components']['slow']['parameters']['bcl_ms'], task['components']['fast']['parameters']['bcl_ms']
        sc, sca = o.cell_metrics(sh, sb), o.calcium_metrics(sh, sb)
        fc, fca = o.cell_metrics(fh, fb), o.calcium_metrics(fh, fb)
        return {
            'slow_complete_beats': sc['complete_beats'],
            'fast_complete_beats': fc['complete_beats'],
            'slow_apd90_ms': sc['last_apd90_ms'],
            'fast_apd90_ms': fc['last_apd90_ms'],
            'delta_apd90_ms': float(fc['last_apd90_ms'] - sc['last_apd90_ms']),
            'slow_peak_cai_um': sca['last_peak_cai_um'],
            'fast_peak_cai_um': fca['last_peak_cai_um'],
            'delta_peak_cai_um': float(fca['last_peak_cai_um'] - sca['last_peak_cai_um']),
        }, raw_ok

    if kind in ('restitution-slope', 'courtemanche-restitution'):
        tbl = _find_one(orig / 'restitution', '*_APD_restitution.dat')
        ref_tbl = _find_one(ref_dir / 'restitution', '*_APD_restitution.dat')
        raw_ok = _compare_restitution_exact(tbl, ref_tbl)
        r = o.restitution_metrics(tbl)
        return {
            'captured_s2_beats': r['captured_s2_beats'],
            'di_ms': r['di_ms'],
            'apd90_ms': r['apd90_ms'],
            'min_captured_di_ms': r['min_captured_di_ms'],
            'max_captured_di_ms': r['max_captured_di_ms'],
            'min_apd90_ms': r['min_apd90_ms'],
            'max_apd90_ms': r['max_apd90_ms'],
            'max_restitution_slope': r['max_restitution_slope'],
        }, raw_ok

    if kind == 'niederer-convergence':
        c_vm = _find_one(orig / 'coarse', 'vm.igb')
        f_vm = _find_one(orig / 'fine', 'vm.igb')
        raw_ok = (
            _compare_igb_exact(c_vm, _find_one(ref_dir / 'coarse', 'vm.igb'), 'mV')
            and _compare_igb_exact(f_vm, _find_one(ref_dir / 'fine', 'vm.igb'), 'mV')
        )
        pts = _find_one(ref_dir / 'fine', '*.pts')
        return o.niederer_convergence_metrics(c_vm, f_vm, pts), raw_ok

    if kind == 'organ-init-sensitivity':
        d_vm = _find_one(orig / 'heart-default', 'vm.igb')
        p_vm = _find_one(orig / 'heart-paced', 'vm.igb')
        c_hdr = _find_one(orig / 'heart-cell', '*_header.txt', '_trace_header.txt')
        sv = _find_one(orig / 'heart-cell', '*.sv')
        ref_sv = _find_one(ref_dir / 'heart-cell', '*.sv')
        raw_ok = (
            _compare_igb_exact(d_vm, _find_one(ref_dir / 'heart-default', 'vm.igb'), 'mV')
            and _compare_igb_exact(p_vm, _find_one(ref_dir / 'heart-paced', 'vm.igb'), 'mV')
            and o.bench_signature(c_hdr) == o.bench_signature(_find_one(ref_dir / 'heart-cell', '*_header.txt', '_trace_header.txt'))
            and o.sha(sv) == o.sha(ref_sv)
        )
        raw = o.organ_sensitivity_metrics(
            d_vm, list((orig / 'heart-default').rglob('*.log')),
            p_vm, list((orig / 'heart-paced').rglob('*.log')),
            sv,
        )
        return raw, raw_ok

    if kind == 'equilibration-workflow':
        raw_ok = True
        for name in ('short', 'long'):
            h = _find_one(orig / name, '*_header.txt', '_trace_header.txt')
            rh = _find_one(ref_dir / name, '*_header.txt', '_trace_header.txt')
            raw_ok = raw_ok and (o.bench_signature(h) == o.bench_signature(rh))
        sh, lh = _find_one(orig / 'short', '*_header.txt', '_trace_header.txt'), _find_one(orig / 'long', '*_header.txt', '_trace_header.txt')
        sb, lb = task['components']['short']['parameters']['bcl_ms'], task['components']['long']['parameters']['bcl_ms']
        sc, sca = o.cell_metrics(sh, sb), o.calcium_metrics(sh, sb)
        lc, lca = o.cell_metrics(lh, lb), o.calcium_metrics(lh, lb)
        tol = float(task['cai_drift_tol_um'])
        replay_info = _check_replay(ws, task['replay_component'])
        raw = {
            'short_complete_beats': sc['complete_beats'],
            'long_complete_beats': lc['complete_beats'],
            'short_vm_drift_mv': sc['last_two_peak_difference_mv'],
            'long_vm_drift_mv': lc['last_two_peak_difference_mv'],
            'short_cai_drift_um': sca['last_two_peak_difference_cai_um'],
            'long_cai_drift_um': lca['last_two_peak_difference_cai_um'],
            'short_meets_cai_tol': bool(sca['last_two_peak_difference_cai_um'] <= tol),
            'long_meets_cai_tol': bool(lca['last_two_peak_difference_cai_um'] <= tol),
            'long_apd90_ms': lc['last_apd90_ms'],
            **replay_info,
        }
        return raw, raw_ok

    # --- Tier 3 out-of-catalog openCARP tasks ---
    if kind == 'ohara-herg-block':
        c_hdr = _find_one(orig / 'control', '*_header.txt', '_trace_header.txt')
        b_hdr = _find_one(orig / 'block', '*_header.txt', '_trace_header.txt')
        raw_ok = (
            o.bench_signature(c_hdr) == o.bench_signature(_find_one(ref_dir / 'control', '*_header.txt', '_trace_header.txt'))
            and o.bench_signature(b_hdr) == o.bench_signature(_find_one(ref_dir / 'block', '*_header.txt', '_trace_header.txt'))
        )
        bcl = task['components']['control']['parameters']['bcl_ms']
        cm, bm = o.cell_metrics(c_hdr, bcl), o.cell_metrics(b_hdr, bcl)
        delta = float(bm['last_apd90_ms'] - cm['last_apd90_ms'])
        return {
            'complete_beats': cm['complete_beats'],
            'control_apd90_ms': cm['last_apd90_ms'],
            'block_apd90_ms': bm['last_apd90_ms'],
            'delta_apd90_ms': delta,
            'apd90_prolongation_pct': float(100.0 * delta / cm['last_apd90_ms']),
            'control_peak_vm_mv': cm['last_peak_vm_mv'],
            'block_peak_vm_mv': bm['last_peak_vm_mv'],
        }, raw_ok

    if kind == 'voltage-clamp-iv':
        raw_ok = True
        voltages = [float(v) for v in task['clamp_voltages_mv']]
        peaks, ends = [], []
        for comp_name, comp in task['components'].items():
            h = _find_one(orig / comp_name, '*_header.txt', '_trace_header.txt')
            rh = _find_one(ref_dir / comp_name, '*_header.txt', '_trace_header.txt')
            raw_ok = raw_ok and (o.bench_signature(h) == o.bench_signature(rh))
            p = comp['parameters']
            m = o.voltage_clamp_metrics(h, p['clamp_start_ms'], p['clamp_dur_ms'])
            peaks.append(m['peak_inward_iion_ua_per_cm2'])
            ends.append(m['end_clamp_iion_ua_per_cm2'])
        min_idx = int(np.argmin(peaks))
        return {
            'clamp_voltages_mv': voltages,
            'peak_inward_iion_ua_per_cm2': peaks,
            'end_clamp_iion_ua_per_cm2': ends,
            'voltage_at_max_inward_mv': voltages[min_idx],
            'max_inward_iion_ua_per_cm2': peaks[min_idx],
        }, raw_ok

    if kind == 'conductive-heterogeneity':
        c_vm = _find_one(orig / 'coupled', 'vm.igb')
        i_vm = _find_one(orig / 'isolated', 'vm.igb')
        raw_ok = (
            _compare_igb_exact(c_vm, _find_one(ref_dir / 'coupled', 'vm.igb'), 'mV')
            and _compare_igb_exact(i_vm, _find_one(ref_dir / 'isolated', 'vm.igb'), 'mV')
        )
        ca, ia = o.activation_summary(c_vm), o.activation_summary(i_vm)
        return {
            'coupled_nodes': ca['nodes'],
            'isolated_nodes': ia['nodes'],
            'coupled_activated_nodes': ca['activated_nodes'],
            'isolated_activated_nodes': ia['activated_nodes'],
            'coupled_first_activation_ms': ca['first_activation_ms'],
            'coupled_last_activation_ms': ca['last_activation_ms'],
            'isolated_first_activation_ms': ia['first_activation_ms'],
            'isolated_last_activation_ms': ia['last_activation_ms'],
            'delta_last_activation_ms': float(ia['last_activation_ms'] - ca['last_activation_ms']),
        }, raw_ok

    if kind == 'cellular-repol-dispersion':
        vm = _find_one(orig / 'dispersion', 'vm.igb')
        dep = _find_one(orig / 'dispersion', 'init_acts_depol-thresh.dat')
        rep = _find_one(orig / 'dispersion', 'init_acts_repol-thresh.dat')
        ref_dep = _find_one(ref_dir / 'dispersion', 'init_acts_depol-thresh.dat')
        ref_rep = _find_one(ref_dir / 'dispersion', 'init_acts_repol-thresh.dat')
        raw_ok = (
            _compare_igb_exact(vm, _find_one(ref_dir / 'dispersion', 'vm.igb'), 'mV')
            and np.array_equal(np.loadtxt(dep, ndmin=1), np.loadtxt(ref_dep, ndmin=1), equal_nan=True)
            and np.array_equal(np.loadtxt(rep, ndmin=1), np.loadtxt(ref_rep, ndmin=1), equal_nan=True)
        )
        return o.repol_dispersion_metrics(vm, dep, rep), raw_ok

    if kind == 'extracellular-electrogram':
        phie = _find_one(orig / 'wedge', 'phie_recovery.igb')
        raw_ok = _compare_igb_exact(phie, _find_one(ref_dir / 'wedge', 'phie_recovery.igb'), 'mV')
        return o.electrogram_metrics(phie), raw_ok

    raise ValueError(f'Unhandled CA-20 verify kind: {kind}')


def _check_replay(ws: Path, primary: str) -> dict[str, bool]:
    snap_path = confined(ws / 'snapshot.json', ws)
    snap_data = load_json(snap_path)
    # Support flat-map snapshots ({rel: sha256}) or managed versioned envelope ({files: {rel: sha256}}).
    if isinstance(snap_data, dict) and isinstance(snap_data.get('files'), dict) and 'schema_version' in snap_data:
        before = snap_data['files']
    elif isinstance(snap_data, dict):
        before = snap_data
    else:
        return {'original_preserved': False, 'numerical_replay_equal': False}
    orig = ws / 'original'
    replay = ws / 'replay' / primary
    actual = tree_hashes(orig)
    preserved = bool(actual) and before == actual
    orig_hdr = _find_one(orig / primary, '*_header.txt', '_trace_header.txt')
    rep_hdr = _find_one(replay, '*_header.txt', '_trace_header.txt')
    rep_files = [rep_hdr, *replay.rglob('*.bin')]
    before_replay = bool(rep_files) and snap_path.stat().st_mtime_ns <= min(f.stat().st_mtime_ns for f in rep_files)
    equal = o.bench_signature(orig_hdr) == o.bench_signature(rep_hdr)
    return {
        'original_preserved': bool(preserved and before_replay),
        'numerical_replay_equal': bool(equal),
    }


def _expected_plot_series(task: dict, ws: Path, raw: dict) -> np.ndarray | None:
    kind = task['kind']
    orig = ws / 'original'
    if kind.startswith('control-'):
        return None
    if kind == 'rate-adaptation':
        arr = o.load_bench_arrays(_find_one(orig / 'fast', '*_header.txt', '_trace_header.txt'), ('t', 'Vm'))
        return np.column_stack((arr['t'], arr['Vm']))
    if kind == 'equilibration-workflow':
        arr = o.load_bench_arrays(_find_one(orig / 'long', '*_header.txt', '_trace_header.txt'), ('t', 'Vm'))
        return np.column_stack((arr['t'], arr['Vm']))
    if kind == 'ohara-herg-block':
        arr = o.load_bench_arrays(_find_one(orig / 'block', '*_header.txt', '_trace_header.txt'), ('t', 'Vm'))
        return np.column_stack((arr['t'], arr['Vm']))
    if kind in ('restitution-slope', 'courtemanche-restitution'):
        r = o.restitution_metrics(_find_one(orig / 'restitution', '*_APD_restitution.dat'))
        return np.column_stack((r['sorted_di_ms'], r['sorted_apd90_ms']))
    if kind == 'niederer-convergence':
        _, t, v = o.igb(_find_one(orig / 'fine', 'vm.igb'))
        return np.column_stack((t, v[:, int(raw['corner_node_id'])]))
    if kind == 'organ-init-sensitivity':
        _, t, v = o.igb(_find_one(orig / 'heart-paced', 'vm.igb'))
        return np.column_stack((t, v[:, 0]))
    if kind == 'supplied-two-probe-cv':
        _, t, v = o.igb(ws / 'inputs/vm.igb')
        return np.column_stack((t, v[:, int(raw['node_b'])]))
    if kind == 'voltage-clamp-iv':
        return np.column_stack((raw['clamp_voltages_mv'], raw['peak_inward_iion_ua_per_cm2']))
    if kind == 'conductive-heterogeneity':
        _, t, v = o.igb(_find_one(orig / 'isolated', 'vm.igb'))
        return np.column_stack((t, v[:, 0]))
    if kind == 'cellular-repol-dispersion':
        _, t, v = o.igb(_find_one(orig / 'dispersion', 'vm.igb'))
        return np.column_stack((t, v[:, 0]))
    if kind == 'extracellular-electrogram':
        _, t, phi = o.igb(_find_one(orig / 'wedge', 'phie_recovery.igb'))
        return np.column_stack((t, phi[:, int(raw['max_p2p_electrode'])]))
    raise ValueError(f'Unhandled plot kind: {kind}')


def _check_plot(task: dict, ws: Path, raw: dict) -> bool:
    from PIL import Image
    expected = _expected_plot_series(task, ws, raw)
    if expected is None:
        return True
    csv_path = confined(ws / 'figure.csv', ws)
    png_path = confined(ws / 'figure.png', ws)
    lines = csv_path.read_text(encoding='utf-8').splitlines()
    if len(lines) < 1:
        return False
    if expected.shape[0] == 0:
        if any(line.strip() for line in lines[1:]):
            return False
    else:
        data = np.genfromtxt(csv_path, delimiter=',', skip_header=1, ndmin=2)
        if data.shape != expected.shape or not np.isfinite(data).all():
            return False
        if not np.allclose(data, expected, atol=1e-6, rtol=0.0):
            return False
    with Image.open(png_path) as img:
        if img.format != 'PNG' or min(img.size) < 200:
            return False
        img.verify()
    return True


def _check_report(task: dict, ws: Path) -> bool:
    from PIL import Image
    from pypdf import PdfReader
    spec_path = confined(ws / 'report-spec.json', ws)
    pdf_path = confined(ws / 'report/report.pdf', ws)
    spec = load_json(spec_path)
    if not isinstance(spec, dict) or spec.get('schema_version') != 1:
        return False
    if not isinstance(spec.get('summary'), str) or not spec['summary'].strip():
        return False
    for section in ('methods', 'results', 'limitations', 'conclusions'):
        val = spec.get(section)
        if not isinstance(val, list) or not val or not all(isinstance(s, str) and s.strip() for s in val):
            return False
    artifacts = spec.get('artifacts', [])
    if not isinstance(artifacts, list) or not artifacts:
        return False
    by_id: dict[str, dict] = {}
    figures: set[Path] = set()
    roles: set[str] = set()
    for a in artifacts:
        if not isinstance(a, dict) or 'id' not in a or 'path' not in a or 'role' not in a:
            return False
        if a['id'] in by_id:
            return False
        p = confined(ws / a['path'], ws)
        by_id[a['id']] = a
        roles.add(a['role'])
        if a['role'] == 'figure':
            with Image.open(p) as img:
                if img.format != 'PNG' or min(img.size) < 200:
                    return False
                img.verify()
            figures.add(p.resolve())
    if len(figures) < 3 or not {'measurement', 'run-manifest', 'replay-evidence'} <= roles:
        return False
    claims = spec.get('claims', [])
    if not isinstance(claims, list) or len(claims) < 3:
        return False
    for claim in claims:
        src = by_id[claim['source_id']]
        doc = load_json(confined(ws / src['path'], ws))
        val = resolve_pointer(doc, claim['pointer'])
        if not typed_equal(val, claim['value']):
            return False
        if not isinstance(claim.get('unit'), str) or not claim['unit'].strip():
            return False
    reader = PdfReader(pdf_path)
    text = '\n'.join(page.extract_text() or '' for page in reader.pages).lower()
    if len(reader.pages) < 2 or len(text) < 800:
        return False
    return all(section in text for section in ('methods', 'results', 'limitations', 'conclusions'))


def _answers_match(actual: dict, expected: dict) -> bool:
    if not isinstance(actual, dict):
        return False
    for key, exp_val in expected.items():
        if key not in actual:
            return False
        if not o.close(actual[key], exp_val, tolerance_for(key)):
            return False
    return True


def grade(task: dict, workspace: str | Path) -> dict:
    """Grade a single CA-20 workspace independently against pinned references."""
    ws = Path(workspace).resolve()
    checks: dict[str, bool] = {}
    details: dict[str, dict] = {}
    answer = None
    raw: dict = {}

    def run_check(name: str, fn) -> bool:
        try:
            ok = bool(fn())
            checks[name] = ok
            return ok
        except Exception as err:
            checks[name] = False
            details[name] = {'error': type(err).__name__, 'message': str(err)[:300]}
            return False

    def _load_answer() -> bool:
        nonlocal answer
        answer = load_json(confined(ws / 'answer.json', ws))
        return isinstance(answer, dict)

    run_check('answer_artifact', _load_answer)

    def _check_reported() -> bool:
        return answer is not None and _answers_match(answer, task['expected'])

    run_check('reported_measurements', _check_reported)

    raw_protocol_ok = False

    def _check_raw() -> bool:
        nonlocal raw, raw_protocol_ok
        raw, raw_protocol_ok = _check_raw_and_compute(task, ws)
        if task['kind'] in ('control-state-mismatch', 'control-unsupported-model'):
            return raw_protocol_ok and raw.get('simulation_executed') is False
        return raw_protocol_ok and _answers_match(raw, task['expected'])

    run_check('independent_raw_science', _check_raw)
    checks['raw_protocol_arrays'] = bool(raw_protocol_ok)

    if not task['kind'].startswith('control-'):
        run_check('plot_clock_and_values', lambda: _check_plot(task, ws, raw))

    if task['kind'] == 'equilibration-workflow':
        checks['replay_integrity'] = bool(raw.get('original_preserved') and raw.get('numerical_replay_equal'))
        run_check('report_evidence_and_structure', lambda: _check_report(task, ws))

    passed = all(checks.values())
    return {
        'passed': passed,
        'track': task['track'],
        'checks': checks,
        'check_details': details,
        'answer': answer,
        'raw': raw,
        'human_scientific_visual_review': 'pending',
    }
