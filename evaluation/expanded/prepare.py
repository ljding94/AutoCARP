"""CA-16 independent reference preparation.

Direct pinned-upstream references only; no AutoCARP runner or scientific imports.
Raw simulator output is private: failures report paths/codes, never log contents.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import time

import numpy as np

from evaluation.ca09 import prepare as upstream_prepare
from evaluation.expanded.design import designs


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary=path.with_suffix(path.suffix+'.tmp')
    temporary.write_text(json.dumps(value, indent=2,allow_nan=False) + '\n');temporary.replace(path)


def _raw_paths(root, task_id, component):
    return Path(root) / 'tasks' / task_id / component


def _expose(output, run_id):
    """Expose run.py's actual output directory at component/<run_id>."""
    output = Path(output)
    destination = output / run_id
    if destination.exists():
        return destination
    candidates = [p for p in (output / 'upstream').iterdir()
                  if p.is_dir() and p.name != '__pycache__']
    if len(candidates) != 1:
        raise RuntimeError(f'Cannot identify upstream run output: {output}')
    destination.symlink_to(candidates[0], target_is_directory=True)
    return destination


def _refs_from_run(output, source, args, run_id):
    upstream_prepare.upstream(output, source, args, run_id)
    return Path(output) / 'upstream' / run_id


def _cell(output, spec):
    p = spec['parameters']
    return _refs_from_run(output, '01_EP_single_cell/01_basic_bench',
        ['--imp', p['model'], '--duration', str(p['duration_ms']),
         '--bcl', str(p['bcl_ms'])], 'pacing')


def _restitution(output, spec):
    p = spec['parameters']
    return _refs_from_run(output, '01_EP_single_cell/02B_APD_restitution',
        ['--imp', p['model'], '--BCL', str(p['bcl_ms']),
         '--prebeats', str(p['prebeats']), '--nbeats', str(p['nbeats']),
         '--CI0', str(p['ci_min_ms']), '--CI1', str(p['ci_max_ms']),
         '--CIinc', str(p['ci_step_ms'])], 'restitution')


def _slab(output, spec):
    p = spec['parameters']
    return _refs_from_run(output, '02_EP_tissue/03G_study_resolution',
        ['--dx', str(p['dx_um']), '--dt', str(p['dt_us']),
         '--tend', str(p['duration_ms'])], 'slab')


def _cv(output, spec):
    p = spec['parameters']
    return _refs_from_run(output, '02_EP_tissue/03A_study_prep_tuneCV',
        ['--model', p['model'], '--resolution', str(p['resolution_um']),
         '--velocity', str(p['velocity_m_per_s']), '--converge', str(p['converge'])],
        'simulation')


def _organ_entries(mesh):
    """Pinned organ geometry/protocol; data coordinates are explicitly um."""
    points = np.loadtxt(Path(mesh).with_suffix('.pts'), skiprows=1)
    lo = points.min(axis=0) - 1
    hi = points.max(axis=0) + 1
    hi[2] = lo[2] + 6000
    entries = {
        'num_imp_regions': 1, 'imp_region[0].name': 'Ventricles',
        'imp_region[0].im': 'DrouhardRoberge',
        'imp_region[0].cellSurfVolRatio': .14, 'imp_region[0].volFrac': 1,
        'num_gregions': 1, 'num_stim': 1, 'stim[0].elec.geom_type': 2,
        'stim[0].pulse.strength': 100, 'stim[0].ptcl.duration': 2,
        'stim[0].ptcl.start': 0, 'num_LATs': 1,
        'lats[0].measurand': 0, 'lats[0].all': 0, 'lats[0].mode': 0,
        'lats[0].threshold': 0, 'lats[0].method': 1,
        'bidomain': 0, 'pstrat': 2, 'parab_solve': 1, 'theta': .5,
        'spacedt': 5, 'timedt': 10,
    }
    for axis in ('il', 'it', 'in', 'el', 'et', 'en'):
        entries[f'gregion[0].g_{axis}'] = .2
    for i in range(3):
        entries[f'stim[0].elec.p0[{i}]'] = float(lo[i])
        entries[f'stim[0].elec.p1[{i}]'] = float(hi[i])
    return entries


def _organ(output, mesh, spec):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    p = spec['parameters']
    entries = _organ_entries(mesh)
    # Complete uninitialized input for agent; direct reference uses its sibling.
    par = output / 'organ.par'
    par.write_text(''.join(f'{k} = {v}\n' for k, v in entries.items()))
    cell_dir = output.parent / 'heart-cell'
    _cell(cell_dir, spec['cell'])
    states = sorted(cell_dir.rglob('*.sv'))
    if not states:
        raise RuntimeError(f'organ pacing produced no state: {cell_dir}')
    shutil.copy2(states[0], output / 'INIT.sv')
    initialized_entries = dict(entries)
    initialized_entries['imp_region[0].im_sv_init'] = str(output / 'INIT.sv')
    initialized = output / 'initialized.par'
    initialized.write_text(''.join(
        f'{k} = {v}\n' for k, v in initialized_entries.items()))
    root, _, env = upstream_prepare.environment()
    manifest = {
        'preparation': 'Direct openCARP +F independent CA-16 organ reference.',
        'parameters': p,
        'resolved_configuration': initialized_entries,
        'uninitialized_input': str(par),
        'initialized_input': str(initialized),
        'state_source': str(states[0]),
        'state_sha256': sha(output / 'INIT.sv'),
        'organ_parameter_sha256': sha(par),
        'initialized_parameter_sha256': sha(initialized),
        'mesh_sources': {ext: sha(Path(mesh).with_suffix('.' + ext))
                         for ext in ('pts', 'elem', 'lon')},
        'coordinate_unit': 'um',
    }
    upstream_prepare.execute(
        [root / 'bin/openCARP', '+F', initialized, '-meshname', mesh,
         '-simID', output / 'simulation', '-dt', str(p['dt_us']),
         '-tend', str(p['duration_ms'])], output, env, manifest)
    return output / 'simulation'


def _prepare_component(root, task, name, spec, mesh):
    output = _raw_paths(root, task['id'], name)
    kind = spec['study']
    if kind == 'cell-pacing':
        _cell(output, spec)
    elif kind == 'apd-restitution':
        _restitution(output, spec)
    elif kind == 'niederer':
        _slab(output, spec)
    elif kind == 'conduction-velocity':
        _cv(output, spec)
    elif kind == 'organ-pacing':
        _organ(output, mesh, spec)
    else:
        raise ValueError(f'Unsupported component study: {kind}')
    return output


def _copy_reference(src, dst):
    """Copy/hardlink an exact completed reference without changing bytes."""
    src, dst = Path(src), Path(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.rglob('*'):
        rel = item.relative_to(src)
        target = dst / rel
        if item.is_symlink():
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                link = os.readlink(item)
                # Absolute links are never shared: they can pin INIT/output paths.
                if os.path.isabs(link):
                    if item.is_dir():
                        _copy_reference(item, target)
                    else:
                        shutil.copy2(item, target)
                else:
                    target.symlink_to(link, target_is_directory=item.is_dir())
        elif item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif item.is_file() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(item, target)
            except OSError:
                shutil.copy2(item, target)


def _rewrite_igb_header(header, updates):
    """Rewrite selected key:value fields in a 1024-byte ASCII IGB header."""
    original = header.decode('ascii').rstrip(' \t\r\n\f\0')
    seen = set()

    def replace(match):
        key = match.group(1)
        if key not in updates:
            return match.group(0)
        seen.add(key)
        return f'{key}:{updates[key]}'

    result = re.sub(r'(\w+):([^\s]+)', replace, original).encode('ascii')
    missing = set(updates) - seen
    for key in sorted(missing):result+=f' {key}:{updates[key]}'.encode('ascii')
    if len(result)>1022:raise ValueError('Rewritten IGB header overflows 1024 bytes')
    return result+b' '*(1022-len(result))+b'\n\f'


def select_clock(raw, first=10, stop=51, step=2):
    """Select actual IGB source frames; preserve all selected data bytes.

    Returns (rewritten_bytes, metadata). Times use ms as recorded in the header;
    no unit inference or numerical interpolation is performed.
    """
    if len(raw) < 1024:
        raise ValueError('IGB too short')
    fields = dict(re.findall(r'(\w+):([^\s]+)', raw[:1024].decode('ascii')))
    n = int(fields['x']) * int(fields['y']) * int(fields['z'])
    nt = int(fields['t'])
    dtype = ('>' if fields['systeme'] == 'big_endian' else '<') + {
        'float': 'f4', 'double': 'f8'}[fields['type']]
    frame_size = n * np.dtype(dtype).itemsize
    if len(raw) != 1024 + nt * frame_size:
        raise ValueError('IGB length/header mismatch')
    indices = list(range(first, min(stop, nt), step))
    if not indices:
        raise ValueError('Trace selection has no source frames')
    source_org = float(fields.get('org_t', 0))
    source_inc = float(fields['inc_t'])
    if fields.get('unites_t')!='ms' or not np.isfinite(source_inc) or source_inc<=0:raise ValueError('Expected actual finite positive ms clock')
    org = source_org + indices[0] * source_inc
    inc = source_inc * step
    dim_t = (indices[-1] - indices[0]) * source_inc
    header = _rewrite_igb_header(raw[:1024], {
        'org_t': f'{org:.12g}', 'inc_t': f'{inc:.12g}',
        't': str(len(indices)), 'dim_t': f'{dim_t:.12g}'})
    frames = bytearray()
    for index in indices:
        start = 1024 + index * frame_size
        frames.extend(raw[start:start + frame_size])
    metadata = {
        'source_indices': indices,
        'source_times_ms': (org + np.arange(len(indices)) * inc).tolist(),
        'source_org_t_ms': source_org, 'source_inc_t_ms': source_inc,
        'org_t_ms': org, 'inc_t_ms': inc, 'dim_t_ms': dim_t,
        'frame_count': len(indices), 'values_per_frame': n,
        'selection': {'start': first, 'stop': stop, 'step': step},
        'frame_bytes_unchanged': True,
    }
    return header + frames, metadata


def _trace(root, task):
    slab_dir = _raw_paths(root, task['id'], 'slab')
    _slab(slab_dir, task['components']['slab'])
    source = next(slab_dir.rglob('vm.igb'))
    task_dir = Path(root) / 'tasks' / task['id']
    fixture, metadata = select_clock(source.read_bytes())
    (task_dir / 'trace.igb').write_bytes(fixture)
    pts_candidates = list(slab_dir.rglob('*.pts'))
    if not pts_candidates:
        raise FileNotFoundError(f'No source mesh .pts for trace: {source}')
    source_pts = pts_candidates[0]
    shutil.copy2(source_pts, task_dir / 'mesh.pts')
    metadata.update({
        'source': str(source), 'source_sha256': sha(source),
        'fixture_sha256': sha(task_dir / 'trace.igb'),
        'mesh_source': str(source_pts),
        'mesh_sha256': sha(task_dir / 'mesh.pts'),
    })
    write(task_dir / 'selection.json', metadata)


def _activation(root, task, mesh):
    _organ(_raw_paths(root, task['id'], 'heart'), mesh,
           task['components']['heart'])


def _progress(root, completed, total, task_id, state):
    write(Path(root) / 'progress.json', {
        'completed': completed, 'total': total, 'task': task_id, 'state': state,
        'updated_unix_s': time.time()})


def create(output, mesh, pilot=False):
    """Prepare all CA-16 references; return expected {task_id: flat metrics}."""
    started = time.time()
    root = Path(output).resolve()
    mesh = Path(mesh).resolve()
    if root.exists():
        raise ValueError('Reference output requires a fresh directory')
    if not mesh.with_suffix('.pts').is_file():
        raise ValueError(f'Missing mesh prefix files: {mesh}')
    root.mkdir(parents=True)
    tasks = designs(pilot)
    mesh_hashes = {ext: sha(mesh.with_suffix('.' + ext))
                   for ext in ('pts', 'elem', 'lon')}
    identity = upstream_prepare.software_identity()
    # Key by complete resolved descriptor, avoiding cross-study protocol aliases.
    cache = {}
    completed = 0
    for task in tasks:
        _progress(root, completed, len(tasks), task['id'], 'running')
        if task['kind'] == 'trace':
            _trace(root, task)
        elif task['kind'] == 'activation':
            key=json.dumps(task['components']['heart'],sort_keys=True)
            if key in cache:
                _copy_reference(cache[key],_raw_paths(root,task['id'],'heart'))
                _copy_reference(cache[key].parent/'heart-cell',root/'tasks'/task['id']/'heart-cell')
            else:_activation(root,task,mesh)
        else:
            for name, spec in task['components'].items():
                key = json.dumps(spec, sort_keys=True)
                output_dir = _raw_paths(root, task['id'], name)
                if key in cache:
                    _copy_reference(cache[key], output_dir)
                else:
                    _prepare_component(root, task, name, spec, mesh)
                    cache[key] = output_dir
        completed += 1
        _progress(root, completed, len(tasks), task['id'], 'complete')
    # Import concurrently-built helper only after preparation.
    from evaluation.expanded.verify import measurements
    expected = {}
    for task in tasks:
        values = measurements(task, root / 'tasks' / task['id'])
        if not isinstance(values, dict):
            raise TypeError(f'measurements must return a flat dict: {task["id"]}')
        if task['kind'] in ('replay', 'workflow-cell', 'workflow-tissue',
                            'workflow-organ'):
            values = {**values, 'original_preserved': True,
                      'numerical_replay_equal': True}
        expected[task['id']] = values
    references = []
    for study in sorted((root / 'tasks').rglob('study.json')):
        try:
            data = json.loads(study.read_text())
        except (OSError, ValueError):
            continue
        references.append({
            'path': str(study.relative_to(root)),
            'command': data.get('command'), 'exit_code': data.get('exit_code'),
            'duration_s': data.get('duration_s'),
            'parameters': data.get('parameters'),
            'source_fingerprints': data.get('source_fingerprints'),
        })
    provenance = {
        'schema': 'ca16-reference-v1',
        'task_id': 'CA-16',
        'pilot': bool(pilot),
        'mesh_prefix': str(mesh),
        'mesh_sha256': mesh_hashes,
        'coordinate_unit': 'um',
        'software': {
            'pinned_revision': '885ef12eda22afe5545d4181e3b189923b54b76f',
            'openCARP': identity['openCARP'],
            'bench_sha256': identity['bench_sha256'],
            'carputils': identity['carputils'],
        },
        'references': references,
        'designs': tasks,
        'expected_metrics': expected,
        'expected_tolerances': {'APD_ms':.11,'Vm_mV':.001,'calcium_uM':.000001,'CV_m_per_s':.0002,'counts_booleans':'exact'},
        'oracle_sha256':sha(Path(__file__).with_name('verify.py')),
        'artifacts':{str(p.relative_to(root)):sha(p) for p in root.rglob('*') if p.is_file() and p.name!='progress.json'},
        'preparation_time_s': time.time() - started,
        'raw_logs': 'private; stdout.log/stderr.log intentionally excluded',
        'input_hashes': {str(p.relative_to(root)): sha(p)
                         for p in root.rglob('*') if p.is_file()
                         and p.name in ('organ.par', 'initialized.par', 'INIT.sv',
                                        'mesh.pts', 'selection.json')},
    }
    write(root / 'provenance.json', provenance)
    write(root / 'expected.json', expected)
    _progress(root, len(tasks), len(tasks), None, 'complete')
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--mesh', required=True)
    parser.add_argument('--pilot', action='store_true')
    args = parser.parse_args()
    try:
        create(args.output, args.mesh, args.pilot)
    except Exception as exc:
        print(json.dumps({'error': type(exc).__name__,
                          'code': getattr(exc, 'returncode', None),
                          'path': str(Path(args.output).resolve())}))
        raise SystemExit(1)


if __name__ == '__main__':
    main()