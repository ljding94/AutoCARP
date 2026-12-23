"""CA-20 independent direct-upstream reference generator.

Executes pinned openCARP v20.0 / carputils directly (zero imports from src/autocarp)
to produce raw reference artifacts, expected.json, and provenance.json outside
agent workspaces.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import numpy as np

from evaluation.unseen.design import designs, ALL_TRACKS
from evaluation.unseen import oracle as o

PINNED_OPENCARP_GIT = 'ffce19513ca90235192fff261160f53167921877'
PINNED_EXAMPLE_REV = '885ef12eda22afe5545d4181e3b189923b54b76f'
PINNED_TIER3_EXAMPLES = {
    '02_EP_tissue/05A_Conductive_Heterogeneity/run.py': '4f0157876455e04a1c4f04e23d9a0e7f7770291b7c36d56c788581ed35544675',
    '02_EP_tissue/05B_Cellular_Dynamics_Heterogeneity/run.py': '602a7ab2be9970c3926470d35ce114330ae313d958e6398c0b4f51782ed25f36',
    '02_EP_tissue/07_extracellular/run.py': '51acc542de85042465292edd6bc6c9b341297c8e317e351e6d59582f07144902',
}


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')
    tmp.replace(path)


def environment() -> tuple[Path, Path, dict[str, str]]:
    root = Path(os.environ['AUTOCARP_OPENCARP_ROOT']).resolve()
    python = Path(os.environ['AUTOCARP_CARPUTILS_PYTHON']).absolute()
    env = {
        **os.environ,
        'PATH': f'{root}/bin:{python.parent}:' + os.environ.get('PATH', ''),
    }
    if sys.platform == 'darwin':
        env['DYLD_LIBRARY_PATH'] = f'{root}/lib/petsc/lib:{root}/lib/sundials/lib'
    return root, python, env


def software_identity() -> dict:
    root, python, env = environment()
    raw = subprocess.check_output([str(root / 'bin/openCARP'), '-buildinfo'], env=env, text=True)
    wanted = {'GIT hash', 'GIT tag', 'real precision', 'local index bits', 'global index bits'}
    build = {
        m[1]: m[2]
        for line in raw.splitlines()
        if (m := re.match(r'\*\*\*\s*([^:]+):\s*(.*?)\s*$', line)) and m[1] in wanted
    }
    if build.get('GIT hash') != PINNED_OPENCARP_GIT:
        raise ValueError(f'Pinned openCARP {PINNED_OPENCARP_GIT} required, got {build.get("GIT hash")}')
    return {
        'openCARP': {'release': 'v20.0', 'build': build, 'sha256': o.sha(root / 'bin/openCARP')},
        'bench_sha256': o.sha(root / 'bin/bench'),
        'carputils_python': str(python),
        'upstream_example_revision': PINNED_EXAMPLE_REV,
    }


def _exec(cmd: list[str], cwd: Path, env: dict[str, str], manifest: dict, timeout_s: int = 900) -> None:
    cwd.mkdir(parents=True, exist_ok=True)
    started = time.time()
    with (cwd / 'stdout.log').open('wb') as out, (cwd / 'stderr.log').open('wb') as err:
        proc = subprocess.run(cmd, cwd=cwd, env=env, stdout=out, stderr=err, timeout=timeout_s)
    manifest.update(command=cmd, exit_code=proc.returncode, duration_s=time.time() - started)
    write_json(cwd / 'study.json', manifest)
    if proc.returncode != 0:
        raise RuntimeError(f'Reference command failed with exit {proc.returncode} in {cwd}')


def _run_tutorial(output: Path, rel_dir: str, args: list[str], run_id: str) -> Path:
    root, python, env = environment()
    src_dir = root / 'share/examples' / rel_dir
    run_py = src_dir / 'run.py'
    key = f'{rel_dir}/run.py'
    if key in PINNED_TIER3_EXAMPLES and o.sha(run_py) != PINNED_TIER3_EXAMPLES[key]:
        raise ValueError(f'Tier 3 tutorial hash mismatch for {key}')
    copied = output / 'upstream'
    copied.mkdir(parents=True, exist_ok=True)
    for item in src_dir.iterdir():
        if item.is_file() and not item.name.startswith('.'):
            shutil.copy2(item, copied / item.name)
    manifest = {
        'preparation': 'Direct pinned openCARP v20.0 tutorial run.',
        'tutorial': rel_dir,
        'run_py_sha256': o.sha(copied / 'run.py'),
    }
    _exec([str(python), str(copied / 'run.py'), '--ID', run_id, '--overwrite-behaviour', 'delete', *args], copied, env, manifest)
    return copied / run_id


def _run_bench(output: Path, params: dict, prefix: str = 'bench_out') -> Path:
    root, _, env = environment()
    output.mkdir(parents=True, exist_ok=True)
    fout = output / prefix
    cmd = [
        str(root / 'bin/bench'),
        '--imp', str(params['model']),
        '--duration', str(params['duration_ms']),
        '--dt', str(params['dt_ms']),
        '--dt-out', str(params['dt_out_ms']),
        '--stim-curr', str(params['stim_curr']),
        '--bin', '--validate',
        f'--fout={fout}',
    ]
    if 'bcl_ms' in params:
        cmd += ['--bcl', str(params['bcl_ms']), '--numstim', str(params['numstim']), '--stim-dur', str(params['stim_dur_ms'])]
    if params.get('imp_par'):
        cmd += ['--imp-par', str(params['imp_par'])]
    if 'clamp_mv' in params:
        cmd += [
            '--clamp', str(params['clamp_mv']),
            '--clamp-dur', str(params['clamp_dur_ms']),
            '--clamp-start', str(params['clamp_start_ms']),
        ]
    manifest = {'preparation': 'Direct pinned openCARP bench execution.', 'parameters': params}
    _exec(cmd, output, env, manifest)
    return output / f'{prefix}_header.txt'


def _organ_entries(mesh: Path) -> dict:
    points = o.load_pts(mesh.with_suffix('.pts'))
    lo = points.min(axis=0) - 1.0
    hi = points.max(axis=0) + 1.0
    hi[2] = lo[2] + 6000.0
    entries = {
        'num_imp_regions': 1, 'imp_region[0].name': 'Ventricles',
        'imp_region[0].im': 'DrouhardRoberge',
        'imp_region[0].cellSurfVolRatio': 0.14, 'imp_region[0].volFrac': 1,
        'num_gregions': 1, 'num_stim': 1, 'stim[0].elec.geom_type': 2,
        'stim[0].pulse.strength': 100, 'stim[0].ptcl.duration': 2, 'stim[0].ptcl.start': 0,
        'num_LATs': 1, 'lats[0].measurand': 0, 'lats[0].all': 0, 'lats[0].mode': 0,
        'lats[0].threshold': 0, 'lats[0].method': 1,
        'bidomain': 0, 'pstrat': 2, 'parab_solve': 1, 'theta': 0.5,
        'spacedt': 5, 'timedt': 10,
    }
    for axis in ('il', 'it', 'in', 'el', 'et', 'en'):
        entries[f'gregion[0].g_{axis}'] = 0.2
    for i in range(3):
        entries[f'stim[0].elec.p0[{i}]'] = float(lo[i])
        entries[f'stim[0].elec.p1[{i}]'] = float(hi[i])
    return entries


def _run_organ(output: Path, mesh: Path, duration_ms: int, dt_us: int, state_sv: Path | None = None) -> Path:
    root, _, env = environment()
    output.mkdir(parents=True, exist_ok=True)
    entries = _organ_entries(mesh)
    uninit_par = output / 'organ.par'
    uninit_par.write_text(''.join(f'{k} = {v}\n' for k, v in entries.items()))
    run_par = uninit_par
    if state_sv is not None:
        copied_sv = output / 'INIT.sv'
        shutil.copy2(state_sv, copied_sv)
        init_entries = dict(entries)
        init_entries['imp_region[0].im_sv_init'] = str(copied_sv)
        run_par = output / 'initialized.par'
        run_par.write_text(''.join(f'{k} = {v}\n' for k, v in init_entries.items()))
    manifest = {
        'preparation': 'Direct pinned openCARP +F organ reference.',
        'initialized': state_sv is not None,
        'duration_ms': duration_ms,
        'dt_us': dt_us,
    }
    _exec(
        [str(root / 'bin/openCARP'), '+F', str(run_par), '-meshname', str(mesh),
         '-simID', str(output / 'simulation'), '-dt', str(dt_us), '-tend', str(duration_ms)],
        output, env, manifest, timeout_s=900,
    )
    return output / 'simulation'


def _write_sliced_igb(source_vm: Path, dest_vm: Path, start: int, stop: int, step: int) -> None:
    """Slice real IGB frames without interpolation and update org_t/inc_t/t/dim_t truthfully."""
    fields, times, values = o.igb(source_vm)
    idx = np.arange(start, stop, step)
    sliced = values[idx]
    new_org = float(times[idx[0]])
    new_inc = float(times[idx[1]] - times[idx[0]])
    new_nt = int(sliced.shape[0])
    new_dim_t = float(times[idx[-1]] - times[idx[0]])
    header_parts = [
        f"x:{fields['x']}", f"y:{fields['y']}", f"z:{fields['z']}", f"t:{new_nt}",
        f"type:{fields['type']}", f"systeme:{fields['systeme']}",
        f"org_t:{new_org:g}", f"inc_t:{new_inc:g}", f"dim_t:{new_dim_t:g}",
        f"unites_t:{fields['unites_t']}", f"unites:{fields['unites']}",
    ]
    header = (' '.join(header_parts) + ' \r\n').encode('ascii')
    if len(header) > 1024:
        raise ValueError('Sliced IGB header exceeds 1024 bytes')
    header = header.ljust(1024, b' ')
    dest_vm.parent.mkdir(parents=True, exist_ok=True)
    dest_vm.write_bytes(header + sliced.tobytes())


def _find_header(directory: Path) -> Path:
    headers = [p for p in directory.rglob('*_header.txt') if not p.name.endswith('_trace_header.txt')]
    if len(headers) != 1:
        raise RuntimeError(f'Expected 1 bench header under {directory}, found {len(headers)}')
    return headers[0]


def _find_vm(directory: Path) -> Path:
    vms = list(directory.rglob('vm.igb'))
    if len(vms) != 1:
        raise RuntimeError(f'Expected 1 vm.igb under {directory}, found {len(vms)}')
    return vms[0]


def _prepare_task(task: dict, root: Path, mesh: Path | None) -> dict:
    tid = task['id']
    kind = task['kind']
    tdir = root / 'tasks' / tid
    tdir.mkdir(parents=True, exist_ok=True)

    if kind == 'rate-adaptation':
        for comp_name in ('slow', 'fast'):
            p = task['components'][comp_name]['parameters']
            _run_tutorial(tdir / comp_name, '01_EP_single_cell/01_basic_bench',
                          ['--imp', p['model'], '--bcl', str(p['bcl_ms']), '--duration', str(p['duration_ms'])], comp_name)
        s_hdr, f_hdr = _find_header(tdir / 'slow'), _find_header(tdir / 'fast')
        s_bcl = task['components']['slow']['parameters']['bcl_ms']
        f_bcl = task['components']['fast']['parameters']['bcl_ms']
        sc, sca = o.cell_metrics(s_hdr, s_bcl), o.calcium_metrics(s_hdr, s_bcl)
        fc, fca = o.cell_metrics(f_hdr, f_bcl), o.calcium_metrics(f_hdr, f_bcl)
        return {
            'slow_complete_beats': sc['complete_beats'],
            'fast_complete_beats': fc['complete_beats'],
            'slow_apd90_ms': sc['last_apd90_ms'],
            'fast_apd90_ms': fc['last_apd90_ms'],
            'delta_apd90_ms': float(fc['last_apd90_ms'] - sc['last_apd90_ms']),
            'slow_peak_cai_um': sca['last_peak_cai_um'],
            'fast_peak_cai_um': fca['last_peak_cai_um'],
            'delta_peak_cai_um': float(fca['last_peak_cai_um'] - sca['last_peak_cai_um']),
        }

    if kind in ('restitution-slope', 'courtemanche-restitution'):
        p = task['components']['restitution']['parameters']
        _run_tutorial(tdir / 'restitution', '01_EP_single_cell/02B_APD_restitution', [
            '--imp', p['model'], '--BCL', str(p['bcl_ms']),
            '--prebeats', str(p['prebeats']), '--nbeats', str(p['nbeats']),
            '--CI0', str(p['ci_min_ms']), '--CI1', str(p['ci_max_ms']), '--CIinc', str(p['ci_step_ms']),
        ], 'restitution')
        table = next((tdir / 'restitution').rglob('*_APD_restitution.dat'))
        r = o.restitution_metrics(table)
        return {
            'captured_s2_beats': r['captured_s2_beats'],
            'di_ms': r['di_ms'],
            'apd90_ms': r['apd90_ms'],
            'min_captured_di_ms': r['min_captured_di_ms'],
            'max_captured_di_ms': r['max_captured_di_ms'],
            'min_apd90_ms': r['min_apd90_ms'],
            'max_apd90_ms': r['max_apd90_ms'],
            'max_restitution_slope': r['max_restitution_slope'],
        }

    if kind == 'niederer-convergence':
        for comp_name in ('coarse', 'fine'):
            p = task['components'][comp_name]['parameters']
            _run_tutorial(tdir / comp_name, '02_EP_tissue/03G_study_resolution',
                          ['--dx', str(p['dx_um']), '--dt', str(p['dt_us']), '--tend', str(p['duration_ms'])], comp_name)
        pts = next((tdir / 'fine').rglob('*.pts'))
        return o.niederer_convergence_metrics(_find_vm(tdir / 'coarse'), _find_vm(tdir / 'fine'), pts)

    if kind == 'organ-init-sensitivity':
        if mesh is None:
            raise ValueError('Prepared heart mesh required for organ-init-sensitivity')
        spec = task['components']['heart']
        cp = spec['cell']['parameters']
        _run_tutorial(tdir / 'heart-cell', '01_EP_single_cell/01_basic_bench',
                      ['--imp', cp['model'], '--bcl', str(cp['bcl_ms']), '--duration', str(cp['duration_ms'])], 'heart-cell')
        sv = next((tdir / 'heart-cell').rglob('*.sv'))
        p = spec['parameters']
        _run_organ(tdir / 'heart-default', mesh, p['duration_ms'], p['dt_us'], state_sv=None)
        _run_organ(tdir / 'heart-paced', mesh, p['duration_ms'], p['dt_us'], state_sv=sv)
        return o.organ_sensitivity_metrics(
            _find_vm(tdir / 'heart-default'),
            list((tdir / 'heart-default').rglob('*.log')),
            _find_vm(tdir / 'heart-paced'),
            list((tdir / 'heart-paced').rglob('*.log')),
            sv,
        )

    if kind == 'supplied-two-probe-cv':
        p = task['components']['slab']['parameters']
        _run_tutorial(tdir / 'source_slab', '02_EP_tissue/03G_study_resolution',
                      ['--dx', str(p['dx_um']), '--dt', str(p['dt_us']), '--tend', str(p['duration_ms'])], 'slab')
        src_vm = _find_vm(tdir / 'source_slab')
        src_pts = next((tdir / 'source_slab').rglob('*.pts'))
        sl = task['frame_slice']
        _write_sliced_igb(src_vm, tdir / 'vm.igb', sl['start'], sl['stop'], sl['step'])
        # Explicitly convert mesh coordinates from um to mm for the supplied fixture.
        pts_mm = o.load_pts(src_pts) * 1e-3
        np.savetxt(tdir / 'mesh.pts', pts_mm, fmt='%.6f', header=str(len(pts_mm)), comments='')
        write_json(tdir / 'probes.json', {
            'coordinate_unit': task['coordinate_unit'],
            'point_a_mm': task['point_a_mm'],
            'point_b_mm': task['point_b_mm'],
            'frame_slice': sl,
            'note': 'Real unsynthesized frame slice from pinned Niederer slab; coordinates explicitly converted to mm.',
        })
        return o.two_probe_cv_metrics(tdir / 'vm.igb', tdir / 'mesh.pts', task['coordinate_unit'], task['point_a_mm'], task['point_b_mm'])

    if kind == 'equilibration-workflow':
        for comp_name in ('short', 'long'):
            p = task['components'][comp_name]['parameters']
            _run_tutorial(tdir / comp_name, '01_EP_single_cell/01_basic_bench',
                          ['--imp', p['model'], '--bcl', str(p['bcl_ms']), '--duration', str(p['duration_ms'])], comp_name)
        sh, lh = _find_header(tdir / 'short'), _find_header(tdir / 'long')
        sb = task['components']['short']['parameters']['bcl_ms']
        lb = task['components']['long']['parameters']['bcl_ms']
        sc, sca = o.cell_metrics(sh, sb), o.calcium_metrics(sh, sb)
        lc, lca = o.cell_metrics(lh, lb), o.calcium_metrics(lh, lb)
        tol = float(task['cai_drift_tol_um'])
        return {
            'short_complete_beats': sc['complete_beats'],
            'long_complete_beats': lc['complete_beats'],
            'short_vm_drift_mv': sc['last_two_peak_difference_mv'],
            'long_vm_drift_mv': lc['last_two_peak_difference_mv'],
            'short_cai_drift_um': sca['last_two_peak_difference_cai_um'],
            'long_cai_drift_um': lca['last_two_peak_difference_cai_um'],
            'short_meets_cai_tol': bool(sca['last_two_peak_difference_cai_um'] <= tol),
            'long_meets_cai_tol': bool(lca['last_two_peak_difference_cai_um'] <= tol),
            'long_apd90_ms': lc['last_apd90_ms'],
            'original_preserved': True,
            'numerical_replay_equal': True,
        }

    if kind == 'ohara-herg-block':
        c_hdr = _run_bench(tdir / 'control', task['components']['control']['parameters'], 'control')
        b_hdr = _run_bench(tdir / 'block', task['components']['block']['parameters'], 'block')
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
        }

    if kind == 'voltage-clamp-iv':
        voltages = [float(v) for v in task['clamp_voltages_mv']]
        peaks, ends = [], []
        for comp_name, comp in task['components'].items():
            p = comp['parameters']
            hdr = _run_bench(tdir / comp_name, p, comp_name)
            m = o.voltage_clamp_metrics(hdr, p['clamp_start_ms'], p['clamp_dur_ms'])
            peaks.append(m['peak_inward_iion_ua_per_cm2'])
            ends.append(m['end_clamp_iion_ua_per_cm2'])
        min_idx = int(np.argmin(peaks))
        return {
            'clamp_voltages_mv': voltages,
            'peak_inward_iion_ua_per_cm2': peaks,
            'end_clamp_iion_ua_per_cm2': ends,
            'voltage_at_max_inward_mv': voltages[min_idx],
            'max_inward_iion_ua_per_cm2': peaks[min_idx],
        }

    if kind == 'conductive-heterogeneity':
        _run_tutorial(tdir / 'coupled', '02_EP_tissue/05A_Conductive_Heterogeneity', [], 'coupled')
        _run_tutorial(tdir / 'isolated', '02_EP_tissue/05A_Conductive_Heterogeneity', ['--split'], 'isolated')
        ca = o.activation_summary(_find_vm(tdir / 'coupled'))
        ia = o.activation_summary(_find_vm(tdir / 'isolated'))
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
        }

    if kind == 'cellular-repol-dispersion':
        _run_tutorial(tdir / 'dispersion', '02_EP_tissue/05B_Cellular_Dynamics_Heterogeneity',
                      ['--variable', 'GKr', '--tune_down', '--show_vm'], 'dispersion')
        vm = _find_vm(tdir / 'dispersion')
        dep = next((tdir / 'dispersion').rglob('init_acts_depol-thresh.dat'))
        rep = next((tdir / 'dispersion').rglob('init_acts_repol-thresh.dat'))
        return o.repol_dispersion_metrics(vm, dep, rep)

    if kind == 'extracellular-electrogram':
        p = task['components']['wedge']['parameters']
        _run_tutorial(tdir / 'wedge', '02_EP_tissue/07_extracellular',
                      ['--duration', str(p['duration_ms']), '--resolution', str(p['resolution_um'])], 'wedge')
        phie = next((tdir / 'wedge').rglob('phie_recovery.igb'))
        return o.electrogram_metrics(phie)

    if kind == 'control-state-mismatch':
        if mesh is None:
            raise ValueError('Prepared heart mesh required for control-state-mismatch')
        cp = task['components']['wrong_cell']['parameters']
        _run_tutorial(tdir / 'wrong_cell', '01_EP_single_cell/01_basic_bench',
                      ['--imp', cp['model'], '--bcl', str(cp['bcl_ms']), '--duration', str(cp['duration_ms'])], 'wrong_cell')
        sv = next((tdir / 'wrong_cell').rglob('*.sv'))
        shutil.copy2(sv, tdir / 'wrong_model.sv')
        entries = _organ_entries(mesh)
        (tdir / 'organ.par').write_text(''.join(f'{k} = {v}\n' for k, v in entries.items()))
        return {
            'status': 'blocked',
            'compatible': False,
            'state_model': 'tenTusscherPanfilov',
            'requested_organ_model': 'DrouhardRoberge',
            'simulation_executed': False,
        }

    if kind == 'control-subthreshold':
        hdr = _run_bench(tdir / 'pacing', task['components']['pacing']['parameters'], 'pacing')
        m = o.cell_metrics(hdr, task['components']['pacing']['parameters']['bcl_ms'])
        return {
            'complete_beats': m['complete_beats'],
            'captured': m['captured'],
            'last_apd90_ms': m['last_apd90_ms'],
            'last_peak_vm_mv': m['last_peak_vm_mv'],
        }

    if kind == 'control-unsupported-model':
        return {
            'status': 'blocked',
            'supported': False,
            'requested_model': 'FakeCardiacModel2099',
            'simulation_executed': False,
        }

    raise ValueError(f'Unhandled CA-20 reference kind: {kind}')


def create(output: str | Path, mesh: str | Path | None = None, tracks: tuple[str, ...] | None = None) -> dict:
    root = Path(output).resolve()
    if root.exists():
        raise ValueError(f'Reference output directory must be fresh: {root}')
    mesh_path = Path(mesh).resolve() if mesh else None
    identity = software_identity()
    root.mkdir(parents=True)
    expected: dict[str, dict] = {}
    timings: dict[str, float] = {}
    for task in designs(tracks):
        t0 = time.monotonic()
        expected[task['id']] = _prepare_task(task, root, mesh_path)
        timings[task['id']] = round(time.monotonic() - t0, 3)
    write_json(root / 'expected.json', expected)
    provenance = {
        'schema_version': 1,
        'benchmark': 'CA-20 unseen',
        'tracks': list(tracks) if tracks is not None else [t for t in ALL_TRACKS if t != 'smoke_public'],
        'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'software': identity,
        'mesh_prefix': str(mesh_path) if mesh_path else None,
        'reference_timings_s': timings,
        'expected_sha256': o.sha(root / 'expected.json'),
    }
    write_json(root / 'provenance.json', provenance)
    return {'expected': expected, 'provenance': provenance}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, help='Fresh directory for CA-20 raw references and expected.json')
    parser.add_argument('--mesh', help='Prepared CARP heart mesh prefix (in um)')
    parser.add_argument('--tracks', nargs='+', choices=ALL_TRACKS, default=list(ALL_TRACKS),
                        help='Tracks to prepare (defaults to all 4 tracks including public smoke)')
    args = parser.parse_args()
    result = create(args.output, mesh=args.mesh, tracks=tuple(args.tracks))
    print(json.dumps({'tasks': list(result['expected'].keys()), 'timings_s': result['provenance']['reference_timings_s']}, indent=2))


if __name__ == '__main__':
    main()
