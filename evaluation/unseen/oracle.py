"""Independent NumPy physics oracle for CA-20 unseen tasks.

Zero imports from src/autocarp. Predefines exact capture, non-monotonic curve,
interpolation, and unresolved-activation semantics before any scored run.
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path
import re
import numpy as np

CAPTURE_EXCURSION_MV = 40.0
SLOPE_MIN_DELTA_DI_MS = 1e-9
STATE_MATCH_TOL_MV = 1e-3


def sha(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def igb(path: str | Path) -> tuple[dict[str, str], np.ndarray, np.ndarray]:
    """Read an IGB file strictly from its 1024-byte ASCII header (org_t/inc_t)."""
    raw = Path(path).read_bytes()
    if len(raw) < 1024:
        raise ValueError(f'Truncated IGB header: {path}')
    fields = dict(re.findall(r'(\w+):([^\s]+)', raw[:1024].decode('ascii')))
    n = int(fields['x']) * int(fields['y']) * int(fields['z'])
    nt = int(fields['t'])
    dtype = ('>' if fields['systeme'] == 'big_endian' else '<') + {
        'float': 'f4', 'double': 'f8'
    }[fields['type']]
    expected_bytes = 1024 + n * nt * np.dtype(dtype).itemsize
    if len(raw) != expected_bytes:
        raise ValueError(f'IGB byte length mismatch ({len(raw)} != {expected_bytes}): {path}')
    values = np.frombuffer(raw, dtype=dtype, offset=1024).reshape(nt, n)
    if not np.isfinite(values).all():
        raise ValueError(f'Nonfinite values in IGB: {path}')
    times = float(fields.get('org_t', 0.0)) + np.arange(nt, dtype=np.float64) * float(fields['inc_t'])
    if fields.get('unites_t') != 'ms':
        raise ValueError(f'Expected ms time unit in IGB header: {fields.get("unites_t")!r}')
    return fields, times, values


def parse_bench_header(header_path: str | Path) -> tuple[str, dict[str, dict]]:
    """Parse bench *_header.txt and verify adjacent leaf binary files."""
    path = Path(header_path)
    lines = path.read_text().splitlines()
    if not lines:
        raise ValueError(f'Empty bench header: {path}')
    endian = '>' if lines[0].split()[0] == '1' else '<'
    entries: dict[str, dict] = {}
    for line in lines[1:]:
        parts = line.split()
        if len(parts) < 4:
            continue
        name = parts[0]
        if Path(name).name != name:
            raise ValueError(f'Bench binary must be an adjacent leaf file: {name}')
        field = name.removesuffix('.bin').split('.')[-1]
        if field in entries:
            raise ValueError(f'Duplicate bench field: {field}')
        width, count = int(parts[2]), int(parts[3])
        if width not in (4, 8) or count < 1:
            raise ValueError(f'Invalid bench width/count for {field}')
        binary = path.parent / name
        if not binary.is_file() or binary.stat().st_size != width * count:
            raise ValueError(f'Missing or truncated bench binary: {binary}')
        entries[field] = {
            'path': binary,
            'dtype': endian + {4: 'f4', 8: 'f8'}[width],
            'width': width,
            'count': count,
            'sha256': sha(binary),
        }
    if not {'t', 'Vm'} <= entries.keys():
        raise ValueError(f'Bench header missing t or Vm: {path}')
    return endian, entries


def bench_signature(header_path: str | Path) -> dict:
    endian, entries = parse_bench_header(header_path)
    return {
        'endian': endian,
        'fields': {
            k: {'sha256': v['sha256'], 'width': v['width'], 'count': v['count']}
            for k, v in entries.items()
        },
    }


def load_bench_arrays(header_path: str | Path, names: tuple[str, ...] = ('t', 'Vm')) -> dict[str, np.ndarray]:
    _, entries = parse_bench_header(header_path)
    out = {}
    for name in names:
        if name not in entries:
            raise ValueError(f'Requested bench field {name!r} missing in {header_path}')
        info = entries[name]
        arr = np.fromfile(info['path'], dtype=info['dtype'])
        if arr.size != info['count'] or not np.isfinite(arr).all():
            raise ValueError(f'Invalid array data for {name} in {header_path}')
        out[name] = arr.astype(np.float64)
    return out


def cell_metrics(header_path: str | Path, bcl_ms: float) -> dict:
    """Compute complete-beat cell metrics with explicit >40 mV capture criterion.

    Predefined rules:
    - Complete beat k spans [t0 + k*BCL, t0 + (k+1)*BCL).
    - Capture requires (peak Vm - beat-start baseline Vm) > 40.0 mV.
    - APD90 starts at the midpoint of the adjacent sample interval with maximal dVm/dt
      and ends at the first linearly interpolated downward 90% repolarization crossing
      after the peak. Subthreshold or incomplete repolarization returns None, never 0.
    """
    arrays = load_bench_arrays(header_path, ('t', 'Vm'))
    t, v = arrays['t'], arrays['Vm']
    n_beats = int(math.floor((t[-1] - t[0] + 1e-9) / bcl_ms))
    if n_beats < 1:
        raise ValueError('No complete pacing windows in bench trace')
    beats = []
    for k in range(n_beats):
        start = t[0] + k * bcl_ms
        end = t[0] + (k + 1) * bcl_ms
        mask = (t >= start - 1e-12) & (t < end - 1e-12)
        bt, bv = t[mask], v[mask]
        if bt.size < 3:
            raise ValueError(f'Beat {k} has too few samples')
        baseline = float(bv[0])
        peak_idx = int(np.argmax(bv))
        peak_vm = float(bv[peak_idx])
        excursion = peak_vm - baseline
        captured = excursion > CAPTURE_EXCURSION_MV
        apd90 = None
        if captured:
            dvdt = np.diff(bv) / np.diff(bt)
            up_idx = int(np.argmax(dvdt))
            t_up = 0.5 * (float(bt[up_idx]) + float(bt[up_idx + 1]))
            thresh = baseline + 0.1 * excursion
            cross = np.flatnonzero(
                (bv[:-1] > thresh) & (bv[1:] <= thresh) & (np.arange(bv.size - 1) >= peak_idx)
            )
            if cross.size > 0:
                j = int(cross[0])
                t_rep = float(bt[j]) + (thresh - float(bv[j])) * (float(bt[j + 1]) - float(bt[j])) / (
                    float(bv[j + 1]) - float(bv[j])
                )
                apd90 = float(t_rep - t_up)
        beats.append({
            'captured': captured,
            'apd90_ms': apd90,
            'peak_vm_mv': peak_vm,
            'baseline_vm_mv': baseline,
            'excursion_mv': excursion,
        })
    last = beats[-1]
    peak_diff = abs(last['peak_vm_mv'] - beats[-2]['peak_vm_mv']) if len(beats) >= 2 else None
    return {
        'complete_beats': len(beats),
        'captured': bool(last['captured']),
        'last_apd90_ms': last['apd90_ms'],
        'last_peak_vm_mv': last['peak_vm_mv'],
        'last_baseline_vm_mv': last['baseline_vm_mv'],
        'last_two_peak_difference_mv': float(peak_diff) if peak_diff is not None else None,
    }


def calcium_metrics(header_path: str | Path, bcl_ms: float) -> dict:
    arrays = load_bench_arrays(header_path, ('t', 'Cai'))
    t, c = arrays['t'], arrays['Cai']
    n_beats = int(math.floor((t[-1] - t[0] + 1e-9) / bcl_ms))
    if n_beats < 2:
        raise ValueError('Calcium drift requires at least two complete pacing windows')
    last = c[(t >= t[0] + (n_beats - 1) * bcl_ms - 1e-12) & (t < t[0] + n_beats * bcl_ms - 1e-12)]
    prev = c[(t >= t[0] + (n_beats - 2) * bcl_ms - 1e-12) & (t < t[0] + (n_beats - 1) * bcl_ms - 1e-12)]
    return {
        'last_peak_cai_um': float(last.max()),
        'last_minimum_cai_um': float(last.min()),
        'last_two_peak_difference_cai_um': float(abs(float(last.max()) - float(prev.max()))),
    }


def voltage_clamp_metrics(header_path: str | Path, clamp_start_ms: float, clamp_dur_ms: float) -> dict:
    """Measure peak inward (min Iion) and end-of-pulse Iion over [clamp_start, clamp_start+clamp_dur]."""
    arrays = load_bench_arrays(header_path, ('t', 'Vm', 'Iion'))
    t, iion = arrays['t'], arrays['Iion']
    clamp_end = clamp_start_ms + clamp_dur_ms
    mask = (t >= clamp_start_ms - 1e-9) & (t <= clamp_end + 1e-9)
    if not mask.any():
        raise ValueError('No samples inside voltage-clamp window')
    window_i = iion[mask]
    return {
        'peak_inward_iion_ua_per_cm2': float(window_i.min()),
        'end_clamp_iion_ua_per_cm2': float(window_i[-1]),
    }


def restitution_metrics(table_path: str | Path) -> dict:
    """Parse S1-S2 restitution table with predefined non-monotonic DI slope handling.

    Predefined rules:
    - Select captured rows where column 2 (index 1) == 'P'.
    - Pair APD(n) column 4 (index 3) with preceding DI(n-1) column 6 (index 5).
    - Keep `di_ms` and `apd90_ms` in file order.
    - For slope calculation on potentially non-monotonic DI sequences: sort captured
      (DI, APD) pairs by ascending DI, then compute adjacent piecewise slopes
      (APD[i+1] - APD[i]) / (DI[i+1] - DI[i]) over all consecutive pairs with
      DI[i+1] - DI[i] > 1e-9 ms. Returns None if fewer than 2 distinct DI values exist.
    """
    rows = [
        line.split()
        for line in Path(table_path).read_text().splitlines()
        if line.strip() and not line.startswith('#')
    ]
    selected = [r for r in rows if len(r) >= 6 and r[1] == 'P']
    di = [float(r[5]) for r in selected]
    apd = [float(r[3]) for r in selected]
    pairs = sorted(zip(di, apd), key=lambda pair: pair[0])
    slopes = [
        (pairs[i + 1][1] - pairs[i][1]) / (pairs[i + 1][0] - pairs[i][0])
        for i in range(len(pairs) - 1)
        if pairs[i + 1][0] - pairs[i][0] > SLOPE_MIN_DELTA_DI_MS
    ]
    return {
        'captured_s2_beats': len(selected),
        'di_ms': di,
        'apd90_ms': apd,
        'sorted_di_ms': [p[0] for p in pairs],
        'sorted_apd90_ms': [p[1] for p in pairs],
        'min_captured_di_ms': float(min(di)) if di else None,
        'max_captured_di_ms': float(max(di)) if di else None,
        'min_apd90_ms': float(min(apd)) if apd else None,
        'max_apd90_ms': float(max(apd)) if apd else None,
        'max_restitution_slope': float(max(slopes)) if slopes else None,
    }


def activation_arrays(vm_path: str | Path, threshold_mv: float = 0.0) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Compute per-node first upward threshold crossing via linear interpolation.

    Unactivated nodes have `active[n] == False` and `lat[n] == np.nan`.
    """
    _, t, v = igb(vm_path)
    cross = (v[:-1] < threshold_mv) & (v[1:] >= threshold_mv)
    active = cross.any(axis=0)
    idx = cross.argmax(axis=0)
    lat = np.full(v.shape[1], np.nan, dtype=np.float64)
    nodes = np.flatnonzero(active)
    if nodes.size:
        i = idx[nodes]
        v0 = v[i, nodes].astype(np.float64)
        v1 = v[i + 1, nodes].astype(np.float64)
        lat[nodes] = t[i] + (threshold_mv - v0) / (v1 - v0) * (t[i + 1] - t[i])
    return t, v, active, lat


def activation_summary(vm_path: str | Path, threshold_mv: float = 0.0) -> dict:
    t, v, active, lat = activation_arrays(vm_path, threshold_mv)
    valid = lat[active]
    return {
        'nodes': int(v.shape[1]),
        'frames': int(len(t)),
        'time_end_ms': float(t[-1]),
        'activated_nodes': int(active.sum()),
        'unactivated_nodes': int((~active).sum()),
        'first_activation_ms': float(valid.min()) if valid.size else None,
        'last_activation_ms': float(valid.max()) if valid.size else None,
    }


def load_pts(pts_path: str | Path) -> np.ndarray:
    return np.loadtxt(Path(pts_path), skiprows=1, ndmin=2).astype(np.float64)


def niederer_convergence_metrics(coarse_vm: str | Path, fine_vm: str | Path, pts_path: str | Path) -> dict:
    """Nodewise temporal convergence metrics on matching-topology Niederer slabs."""
    _, _, active_c, lat_c = activation_arrays(coarse_vm)
    _, _, active_f, lat_f = activation_arrays(fine_vm)
    if lat_c.size != lat_f.size:
        raise ValueError('Coarse and fine slabs must share node count')
    pts = load_pts(pts_path)
    if pts.shape[0] != lat_c.size:
        raise ValueError('Mesh .pts node count differs from vm.igb')
    # Corner farthest from origin (0,0,0) in Euclidean distance; deterministic tie-break by smallest index.
    dists = np.linalg.norm(pts, axis=1)
    corner_node = int(np.argmax(dists))
    mutual = active_c & active_f
    if not mutual.any():
        raise ValueError('No mutually activated nodes between coarse and fine slabs')
    abs_diff = np.abs(lat_f[mutual] - lat_c[mutual])
    c_last = float(np.nanmax(lat_c)) if active_c.any() else None
    f_last = float(np.nanmax(lat_f)) if active_f.any() else None
    c_corner = float(lat_c[corner_node]) if active_c[corner_node] else None
    f_corner = float(lat_f[corner_node]) if active_f[corner_node] else None
    return {
        'nodes': int(lat_c.size),
        'coarse_activated_nodes': int(active_c.sum()),
        'fine_activated_nodes': int(active_f.sum()),
        'coarse_last_activation_ms': c_last,
        'fine_last_activation_ms': f_last,
        'delta_last_activation_ms': (f_last - c_last) if (f_last is not None and c_last is not None) else None,
        'max_abs_node_lat_diff_ms': float(abs_diff.max()),
        'mean_abs_node_lat_diff_ms': float(abs_diff.mean()),
        'corner_node_id': corner_node,
        'corner_lat_coarse_ms': c_corner,
        'corner_lat_fine_ms': f_corner,
        'corner_lat_diff_ms': (f_corner - c_corner) if (f_corner is not None and c_corner is not None) else None,
    }


def organ_sensitivity_metrics(
    default_vm: str | Path,
    default_logs: list[Path],
    paced_vm: str | Path,
    paced_logs: list[Path],
    state_sv: str | Path,
) -> dict:
    """Paired initialization sensitivity metrics on prepared ventricles."""
    _, vd, active_d, lat_d = activation_arrays(default_vm)
    _, vp, active_p, lat_p = activation_arrays(paced_vm)
    if vd.shape[1] != vp.shape[1]:
        raise ValueError('Default and paced organ meshes differ in node count')
    sv_text = Path(state_sv).read_text()
    sv_vm = float(sv_text.splitlines()[0].split('#')[0])
    default_loaded = any('read_sv(): Initialization using file:' in p.read_text(errors='replace') for p in default_logs)
    paced_loaded = any('read_sv(): Initialization using file:' in p.read_text(errors='replace') for p in paced_logs)
    mutual = active_d & active_p
    max_lat_diff = float(np.max(np.abs(lat_p[mutual] - lat_d[mutual]))) if mutual.any() else None
    d_first = float(np.nanmin(lat_d)) if active_d.any() else None
    p_first = float(np.nanmin(lat_p)) if active_p.any() else None
    d_f0 = float(vd[0, 0])
    p_f0 = float(vp[0, 0])
    return {
        'nodes': int(vd.shape[1]),
        'default_state_loaded': bool(default_loaded),
        'paced_state_loaded': bool(paced_loaded),
        'default_frame_zero_vm_mv': d_f0,
        'paced_frame_zero_vm_mv': p_f0,
        'delta_frame_zero_vm_mv': float(p_f0 - d_f0),
        'all_paced_initial_nodes_match': bool(np.all(np.abs(vp[0].astype(np.float64) - sv_vm) < STATE_MATCH_TOL_MV)),
        'default_activated_nodes': int(active_d.sum()),
        'paced_activated_nodes': int(active_p.sum()),
        'delta_activated_nodes': int(active_p.sum()) - int(active_d.sum()),
        'default_first_activation_ms': d_first,
        'paced_first_activation_ms': p_first,
        'max_abs_mutually_activated_lat_diff_ms': max_lat_diff,
    }


def two_probe_cv_metrics(
    vm_path: str | Path,
    pts_path: str | Path,
    coordinate_unit: str,
    point_a: list[float],
    point_b: list[float],
) -> dict:
    """Compute true-clock Euclidean two-probe conduction velocity from supplied recording."""
    if coordinate_unit not in ('mm', 'um'):
        raise ValueError(f'Unsupported coordinate unit: {coordinate_unit}')
    scale_to_mm = 1.0 if coordinate_unit == 'mm' else 1e-3
    h, t, v = igb(vm_path)
    pts_mm = load_pts(pts_path) * scale_to_mm
    pa = np.asarray(point_a, dtype=np.float64) * scale_to_mm
    pb = np.asarray(point_b, dtype=np.float64) * scale_to_mm
    node_a = int(np.argmin(np.linalg.norm(pts_mm - pa, axis=1)))
    node_b = int(np.argmin(np.linalg.norm(pts_mm - pb, axis=1)))
    _, _, active, lat = activation_arrays(vm_path)
    arr_a = float(lat[node_a]) if active[node_a] else None
    arr_b = float(lat[node_b]) if active[node_b] else None
    dist_mm = float(np.linalg.norm(pts_mm[node_b] - pts_mm[node_a]))
    cv = float(dist_mm / (arr_b - arr_a)) if (arr_a is not None and arr_b is not None and arr_b > arr_a) else None
    return {
        'nodes': int(v.shape[1]),
        'frames': int(len(t)),
        'time_start_ms': float(t[0]),
        'time_end_ms': float(t[-1]),
        'time_step_ms': float(t[1] - t[0]),
        'node_a': node_a,
        'node_b': node_b,
        'distance_mm': dist_mm,
        'arrival_a_ms': arr_a,
        'arrival_b_ms': arr_b,
        'conduction_velocity_m_per_s': cv,
        'activated_nodes': int(active.sum()),
        'unactivated_nodes': int((~active).sum()),
    }


def repol_dispersion_metrics(vm_path: str | Path, depol_dat: str | Path, repol_dat: str | Path) -> dict:
    """Compute spatial APD dispersion from 05B depol/repol activation files."""
    _, t, v = igb(vm_path)
    dep = np.loadtxt(Path(depol_dat), ndmin=1).astype(np.float64)
    rep = np.loadtxt(Path(repol_dat), ndmin=1).astype(np.float64)
    if dep.size != v.shape[1] or rep.size != v.shape[1]:
        raise ValueError('Depol/repol array length does not match vm.igb nodes')
    valid = np.isfinite(dep) & np.isfinite(rep) & (dep >= 0.0) & (rep > dep)
    apd = rep[valid] - dep[valid]
    return {
        'nodes': int(v.shape[1]),
        'frames': int(len(t)),
        'time_end_ms': float(t[-1]),
        'repolarized_nodes': int(valid.sum()),
        'unrepolarized_nodes': int((~valid).sum()),
        'min_apd_ms': float(apd.min()) if apd.size else None,
        'max_apd_ms': float(apd.max()) if apd.size else None,
        'mean_apd_ms': float(apd.mean()) if apd.size else None,
        'apd_dispersion_ms': float(apd.max() - apd.min()) if apd.size else None,
    }


def electrogram_metrics(phie_path: str | Path) -> dict:
    """Compute unipolar extracellular electrogram amplitudes and intrinsic deflections."""
    h, t, phi = igb(phie_path)
    p2p = np.ptp(phi.astype(np.float64), axis=0)
    dphi_dt = np.diff(phi.astype(np.float64), axis=0) / np.diff(t)[:, None]
    min_idx = np.argmin(dphi_dt, axis=0)
    intrinsic_t = 0.5 * (t[min_idx] + t[min_idx + 1])
    max_elec = int(np.argmax(p2p))
    return {
        'electrodes': int(phi.shape[1]),
        'frames': int(len(t)),
        'time_end_ms': float(t[-1]),
        'phie_unit': h.get('unites', ''),
        'peak_to_peak_mv': [float(x) for x in p2p],
        'max_p2p_electrode': max_elec,
        'max_p2p_mv': float(p2p[max_elec]),
        'intrinsic_deflection_ms': [float(x) for x in intrinsic_t],
    }


def close(actual, expected, tolerance: float = 1e-3) -> bool:
    if isinstance(expected, bool):
        return actual is expected
    if isinstance(expected, str):
        return actual == expected
    if expected is None:
        return actual is None
    if type(expected) is int:
        return type(actual) is int and actual == expected
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(close(a, b, tolerance) for a, b in zip(actual, expected))
        )
    if isinstance(actual, bool) or not isinstance(actual, (int, float)):
        return False
    return bool(math.isfinite(actual) and abs(float(actual) - float(expected)) <= tolerance)
