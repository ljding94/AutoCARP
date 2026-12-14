"""Reusable measurements from openCARP outputs, independent of recipe and host."""
from __future__ import annotations

import array
import hashlib
import math
import re
import struct
import sys
from pathlib import Path


class ScienceError(ValueError):
    """An output cannot support the requested scientific measurement."""


def fingerprint(path):
    path = Path(path)
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return {'path': str(path.resolve()), 'sha256': digest.hexdigest(), 'bytes': path.stat().st_size}


def igb_info(path):
    path = Path(path)
    with path.open('rb') as stream:
        raw = stream.read(1024)
    if len(raw) != 1024:
        raise ScienceError('Truncated IGB header')
    fields = dict(re.findall(r'([A-Za-z_][\w]*):([^\s]+)', raw.decode('ascii', errors='replace')))
    try:
        nodes = math.prod(int(fields[k]) for k in ('x', 'y', 'z'))
        frames = int(fields['t'])
        size = {'float': 4, 'double': 8}[fields['type']]
        increment = float(fields['inc_t'])
        origin = float(fields.get('org_t', 0))
    except (KeyError, ValueError) as error:
        raise ScienceError(f'Missing or invalid IGB dimensions, type, or inc_t: {error}') from error
    if nodes <= 0 or frames <= 0 or not math.isfinite(increment) or increment <= 0 or not math.isfinite(origin):
        raise ScienceError('IGB requires positive dimensions and finite timing')
    if fields.get('systeme') not in ('little_endian', 'big_endian'):
        raise ScienceError('IGB byte order must be explicit')
    if fields.get('unites_t') != 'ms':
        raise ScienceError('Expected explicit IGB time units ms')
    expected = 1024 + nodes * frames * size
    if path.stat().st_size != expected:
        raise ScienceError(f'IGB byte count mismatch: expected {expected}, found {path.stat().st_size}')
    return {**fingerprint(path), 'nodes': nodes, 'frames': frames, 'sample_bytes': size,
            'quantity_unit': fields.get('unites'), 'time_unit': 'ms',
            'time_start_ms': origin, 'time_step_ms': increment,
            'time_end_ms': origin + (frames - 1) * increment, 'header': fields,
            'note': 'Frame times come from org_t and inc_t. Simulator timedt is not the spatial IGB interval.'}


def igb_trace(path, node=0):
    info = igb_info(path)
    if not isinstance(node, int) or not 0 <= node < info['nodes']:
        raise ScienceError(f'Node {node} outside [0, {info["nodes"]})')
    endian = '<' if info['header']['systeme'] == 'little_endian' else '>'
    fmt = endian + ('f' if info['sample_bytes'] == 4 else 'd')
    values = []
    with Path(path).open('rb') as stream:
        for frame in range(info['frames']):
            stream.seek(1024 + (frame * info['nodes'] + node) * info['sample_bytes'])
            values.append(struct.unpack(fmt, stream.read(info['sample_bytes']))[0])
    if not all(math.isfinite(v) for v in values):
        raise ScienceError('Nonfinite samples in trace')
    return {'source': info, 'node': node,
            'time_ms': [info['time_start_ms'] + i * info['time_step_ms'] for i in range(info['frames'])],
            'values': values, 'quantity_unit': info['quantity_unit'], 'time_unit': 'ms'}


def bench_trace(header_path, quantity='Vm'):
    """Read the per-field float widths and byte order declared by bench --bin."""
    path = Path(header_path)
    if quantity=='Cai' and not any(model in path.name for model in ('tenTusscherPanfilov','DrouhardRoberge')):
        raise ScienceError('Calcium units are pinned only for tenTusscherPanfilov and DrouhardRoberge bench headers')
    lines = path.read_text().splitlines()
    if not lines or lines[0].split()[0] not in ('0', '1'):
        raise ScienceError('Invalid bench endian header')
    big = lines[0].split()[0] == '1'
    fields = {}
    sources = []
    for line in lines[1:]:
        tokens = line.split()
        if len(tokens) < 4:
            continue
        filename, _, width, count = tokens[:4]
        key = filename.removesuffix('.bin').split('.')[-1]
        if key not in (quantity, 't'):
            continue
        file = (path.parent / filename).resolve()
        if not file.is_relative_to(path.parent.resolve()):
            raise ScienceError('Bench field path escapes its header directory')
        width, count = int(width), int(count)
        if width not in (4, 8) or count < 2 or file.stat().st_size != width * count:
            raise ScienceError('Bench binary size differs from declared width/count')
        values = array.array('f' if width == 4 else 'd')
        values.frombytes(file.read_bytes())
        if big != (sys.byteorder == 'big'):
            values.byteswap()
        fields[key] = list(values)
        sources.append(fingerprint(file))
    if quantity not in fields or 't' not in fields or len(fields[quantity]) != len(fields['t']):
        raise ScienceError(f'Bench header does not contain aligned {quantity} and time fields')
    times, values = fields['t'], fields[quantity]
    if not all(math.isfinite(v) for v in times + values) or any(b <= a for a, b in zip(times, times[1:])):
        raise ScienceError('Bench times must increase and samples must be finite')
    units = {'Vm': 'mV', 'Cai': 'uM'}
    if quantity not in units:
        raise ScienceError('Supported bench quantities are Vm (mV) and Cai (uM)')
    return {'source': fingerprint(path), 'field_sources': sources, 'time_ms': times,
            'values': values, 'quantity_unit': units[quantity], 'time_unit': 'ms'}


def cell_metrics(header_path, bcl_ms, quantity='Vm'):
    if not math.isfinite(bcl_ms) or bcl_ms <= 0:
        raise ScienceError('BCL must be positive and finite')
    trace = bench_trace(header_path, quantity)
    times, values = trace['time_ms'], trace['values']
    if abs(times[0]/bcl_ms-round(times[0]/bcl_ms))>1e-8:
        raise ScienceError('Recording does not begin at a BCL boundary; explicit protocol alignment is required')
    beats = []
    for beat in range(int((times[-1] - times[0]) // bcl_ms)):
        start = times[0] + beat * bcl_ms
        rows = [(t, v) for t, v in zip(times, values) if start <= t < start + bcl_ms]
        if len(rows) < 3:
            continue
        t, v = zip(*rows)
        peak = max(range(len(v)), key=v.__getitem__)
        result = {'beat': beat + 1, 'start_ms': start, 'baseline': v[0],
                  'peak': v[peak], 'minimum': min(v), 'peak_time_ms': t[peak]}
        if quantity == 'Vm':
            upstroke = max(range(1, len(v)), key=lambda i: (v[i]-v[i-1])/(t[i]-t[i-1]))
            activation = (t[upstroke] + t[upstroke-1]) / 2
            threshold = v[0] + .1 * (v[peak] - v[0])
            repol = next((t[i-1] + (threshold-v[i-1])*(t[i]-t[i-1])/(v[i]-v[i-1])
                          for i in range(peak+1, len(v)) if v[i-1] > threshold >= v[i]), None)
            result.update(activation_ms=activation, repolarization90_ms=repol,
                          apd90_ms=repol-activation if repol is not None and v[peak]-v[0]>40 else None)
        beats.append(result)
    return {'source': trace['source'], 'field_sources': trace['field_sources'],
            'bcl_ms': bcl_ms, 'quantity': quantity, 'quantity_unit': trace['quantity_unit'],
            'beats': beats, 'last_beat': beats[-1] if beats else None,
            'last_two_peak_difference': abs(beats[-1]['peak']-beats[-2]['peak']) if len(beats)>1 else None,
            'apd90_definition': 'Max dV/dt midpoint to first post-peak 90% repolarization crossing, linear interpolation, beat-start baseline',
            'limitations': 'Complete recorded beats only. Peak differences alone do not establish convergence of the full state vector.'}


def activation_times(path, threshold_mv=0.0):
    info = igb_info(path)
    if info['quantity_unit'] != 'mV' or not math.isfinite(threshold_mv):
        raise ScienceError('Activation measurement requires Vm in mV and a finite threshold')
    endian = info['header']['systeme'] == 'big_endian'
    previous = None
    times = [None] * info['nodes']
    with Path(path).open('rb') as stream:
        stream.seek(1024)
        for frame in range(info['frames']):
            values = array.array('f' if info['sample_bytes'] == 4 else 'd')
            values.frombytes(stream.read(info['nodes'] * info['sample_bytes']))
            if endian != (sys.byteorder == 'big'):
                values.byteswap()
            if not all(math.isfinite(v) for v in values):
                raise ScienceError('Nonfinite Vm in spatial field')
            if previous is not None:
                for node, (a, b) in enumerate(zip(previous, values)):
                    if times[node] is None and a < threshold_mv <= b:
                        times[node] = info['time_start_ms'] + (frame-1 + (threshold_mv-a)/(b-a))*info['time_step_ms']
            previous = values
    active = [t for t in times if t is not None]
    return {'source': info, 'threshold_mv': threshold_mv, 'activation_ms': times,
            'activated_nodes': len(active), 'unactivated_nodes': len(times)-len(active),
            'first_activation_ms': min(active) if active else None,
            'last_activation_ms': max(active) if active else None,
            'definition': 'First upward Vm threshold crossing, linearly interpolated between recorded frames. Nodes initially above threshold have no inferred activation.'}


def read_points(path):
    with Path(path).open() as stream:
        count = int(next(stream))
        points = [tuple(float(x) for x in line.split()) for line in stream if line.strip()]
    if len(points) != count or any(len(p)!=3 or not all(math.isfinite(x) for x in p) for p in points):
        raise ScienceError('Invalid point count or coordinates')
    return points


def mesh_info(points_path, coordinate_unit):
    if coordinate_unit not in ('um', 'mm'):
        raise ScienceError('Explicit mesh coordinate_unit must be um or mm; .pts does not encode units')
    points = read_points(points_path)
    factor = .001 if coordinate_unit == 'um' else 1
    bounds = [[min(p[d] for p in points)*factor, max(p[d] for p in points)*factor] for d in range(3)]
    return {'source': fingerprint(points_path), 'nodes': len(points), 'coordinate_unit': coordinate_unit,
            'bounds_mm': bounds, 'extent_mm': [b-a for a,b in bounds]}


def conduction_speed(igb_path, points_path, node_a, node_b, coordinate_unit):
    if coordinate_unit not in ('um','mm'):
        raise ScienceError('Explicit coordinate_unit um or mm required')
    points = read_points(points_path)
    info = igb_info(igb_path)
    if info['nodes'] != len(points) or node_a==node_b or not all(0<=n<len(points) for n in (node_a,node_b)):
        raise ScienceError('Mesh/node selection does not match IGB')
    traces = [igb_trace(igb_path, n) for n in (node_a,node_b)]
    if info['quantity_unit'] != 'mV':
        raise ScienceError('Conduction speed requires Vm in mV')
    def crossing(trace):
        return next((trace['time_ms'][i-1] + (-a)*(trace['time_ms'][i]-trace['time_ms'][i-1])/(b-a)
                     for i,(a,b) in enumerate(zip(trace['values'],trace['values'][1:]),1) if a<0<=b),None)
    arrivals = [crossing(t) for t in traces]
    distance = math.dist(points[node_a],points[node_b]) * (.001 if coordinate_unit=='um' else 1)
    delta = None if None in arrivals else arrivals[1]-arrivals[0]
    return {'source': info, 'mesh_source': fingerprint(points_path), 'nodes': [node_a,node_b],
            'arrival_ms': arrivals, 'distance_mm': distance,
            'speed_m_per_s': distance/delta if delta is not None and delta>0 else None,
            'limitations': 'Apparent point-to-point speed at 0 mV. Interpret as CV only for a suitable propagation geometry and direction.'}


def restitution_summary(path):
    rows=[]
    for line in Path(path).read_text().splitlines():
        if not line.strip() or line.lstrip().startswith('#'):continue
        fields=line.split()
        if len(fields)!=10:raise ScienceError('Expected the pinned 10-column bench AP statistics format')
        values=[float(v) for v in fields[2:]]
        if not all(math.isfinite(v) for v in values):raise ScienceError('Nonfinite restitution data')
        rows.append({'beat':int(fields[0]),'prematurity':fields[1],
                     'upstream_steady_state_flag':int(values[0]),'apd90_ms':values[1],
                     'di_ms':values[3],'following_di_ms':values[2],'activation_ms':values[7]})
    if not rows:raise ScienceError('No captured APD rows')
    return {'source':fingerprint(path),'rows':rows,'captured_premature_beats':sum(r['prematurity']=='P' for r in rows),
            'di_definition':'Preceding diastolic interval DI(n-1), paired with APD(n)',
            'apd90_min_ms':min(r['apd90_ms'] for r in rows),'apd90_max_ms':max(r['apd90_ms'] for r in rows),
            'limitations':'Captured beats only. Failed capture is not zero APD. This table does not independently establish steady-state convergence.'}


def cv_summary(path):
    rows=[[float(x) for x in line.split()] for line in Path(path).read_text().splitlines() if line.strip() and not line.startswith('#')]
    if not rows or any(len(r)!=4 or not all(math.isfinite(v) and v>0 for v in r) for r in rows):
        raise ScienceError('Expected CV, gi, ge, gm as four positive finite values')
    return {'source':fingerprint(path),'speed_m_per_s':rows[-1][0],
            'intracellular_conductivity_S_per_m':rows[-1][1],
            'extracellular_conductivity_S_per_m':rows[-1][2],
            'monodomain_conductivity_S_per_m':rows[-1][3]}
