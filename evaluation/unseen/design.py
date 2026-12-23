"""CA-20 unseen benchmark descriptors: 6 Tier 2 (in-scope), 6 Tier 3 (out-of-catalog),
3 separate integrity controls, and 2 disjoint public smoke tasks.

Never pooled with historical CA-16 (18 Tier 1 tasks) or CA-18 (18 harder variants).
"""
from __future__ import annotations

from copy import deepcopy

TRACK_TIER2 = 'tier2_in_scope'
TRACK_TIER3 = 'tier3_out_of_catalog'
TRACK_CONTROL = 'control_integrity'
TRACK_SMOKE = 'smoke_public'

ALL_TRACKS = (TRACK_TIER2, TRACK_TIER3, TRACK_CONTROL, TRACK_SMOKE)


def _cell(bcl_ms: int, duration_ms: int, model: str = 'tenTusscherPanfilov') -> dict:
    return {'study': 'cell-pacing', 'parameters': {'model': model, 'bcl_ms': bcl_ms, 'duration_ms': duration_ms}}


def _restitution(bcl_ms: int, prebeats: int, nbeats: int, ci_min_ms: int, ci_max_ms: int, ci_step_ms: int, model: str = 'tenTusscherPanfilov') -> dict:
    return {
        'study': 'apd-restitution',
        'parameters': {
            'model': model,
            'bcl_ms': bcl_ms,
            'prebeats': prebeats,
            'nbeats': nbeats,
            'ci_min_ms': ci_min_ms,
            'ci_max_ms': ci_max_ms,
            'ci_step_ms': ci_step_ms,
        },
    }


def _slab(dx_um: int, dt_us: int, duration_ms: int) -> dict:
    return {'study': 'niederer', 'parameters': {'dx_um': dx_um, 'dt_us': dt_us, 'duration_ms': duration_ms}}


def _organ(duration_ms: int, bcl_ms: int = 500, cell_duration_ms: int = 2000) -> dict:
    return {
        'study': 'organ-pacing',
        'parameters': {
            'model': 'DrouhardRoberge',
            'duration_ms': duration_ms,
            'dt_us': 100,
            'field_interval_ms': 5,
            'conductivity_S_per_m': 0.2,
            'stimulus_depth_mm': 6,
            'coordinate_unit': 'um',
        },
        'cell': _cell(bcl_ms, cell_duration_ms, model='DrouhardRoberge'),
    }


def _bench_direct(imp: str, bcl_ms: int, numstim: int, duration_ms: int, stim_curr: float, stim_dur: float = 1.0, imp_par: str = '') -> dict:
    params = {
        'model': imp,
        'bcl_ms': bcl_ms,
        'numstim': numstim,
        'duration_ms': duration_ms,
        'dt_ms': 0.01,
        'dt_out_ms': 0.1,
        'stim_curr': stim_curr,
        'stim_dur_ms': stim_dur,
    }
    if imp_par:
        params['imp_par'] = imp_par
    return {'study': 'bench-direct', 'parameters': params}


def _vclamp_step(clamp_mv: float, model: str = 'tenTusscherPanfilov') -> dict:
    return {
        'study': 'voltage-clamp',
        'parameters': {
            'model': model,
            'clamp_mv': clamp_mv,
            'clamp_start_ms': 10.0,
            'clamp_dur_ms': 100.0,
            'duration_ms': 120.0,
            'dt_ms': 0.01,
            'dt_out_ms': 0.1,
            'stim_curr': 0.0,
        },
    }


def designs(tracks: tuple[str, ...] | None = None) -> list[dict]:
    """Return frozen CA-20 task descriptors filtered by requested tracks."""
    selected = set(tracks) if tracks is not None else {TRACK_TIER2, TRACK_TIER3, TRACK_CONTROL}
    unknown = selected - set(ALL_TRACKS)
    if unknown:
        raise ValueError(f'Unknown CA-20 track(s): {sorted(unknown)}')

    items: list[dict] = []

    def add(tid: str, track: str, family: str, kind: str, components: dict, seconds: int, **extra):
        if track in selected:
            items.append({
                'id': tid,
                'track': track,
                'family': family,
                'kind': kind,
                'components': components,
                'seconds': seconds,
                **extra,
            })

    # --- Tier 2: 6 Unseen In-Scope Scientific Problems (solvable with frozen 45d6cdf) ---
    add(
        't2-rate-adaptation',
        TRACK_TIER2,
        'cell-comparative',
        'rate-adaptation',
        {'slow': _cell(1000, 4000), 'fast': _cell(350, 2800)},
        360,
    )
    add(
        't2-restitution-slope',
        TRACK_TIER2,
        'restitution-analysis',
        'restitution-slope',
        {'restitution': _restitution(600, 6, 4, 250, 550, 25)},
        360,
    )
    add(
        't2-niederer-convergence',
        TRACK_TIER2,
        'tissue-convergence',
        'niederer-convergence',
        {'coarse': _slab(500, 25, 70), 'fine': _slab(500, 10, 70)},
        600,
    )
    add(
        't2-organ-init-sensitivity',
        TRACK_TIER2,
        'organ-sensitivity',
        'organ-init-sensitivity',
        {'heart': _organ(120, bcl_ms=500, cell_duration_ms=2000)},
        1200,
    )
    add(
        't2-supplied-two-probe-cv',
        TRACK_TIER2,
        'supplied-forensics',
        'supplied-two-probe-cv',
        {'slab': _slab(500, 10, 80)},
        300,
        frame_slice={'start': 6, 'stop': 66, 'step': 2},
        coordinate_unit='mm',
        point_a_mm=[5.0, 2.0, 1.5],
        point_b_mm=[15.0, 5.0, 1.5],
    )
    add(
        't2-equilibration-workflow',
        TRACK_TIER2,
        'workflow-decision',
        'equilibration-workflow',
        {'short': _cell(500, 1500), 'long': _cell(500, 4000)},
        1200,
        cai_drift_tol_um=0.005,
        replay_component='long',
    )

    # --- Tier 3: 6 Unseen Out-of-Catalog openCARP v20.0 Scientific Problems ---
    add(
        't3-ohara-herg-block',
        TRACK_TIER3,
        'pharmacology',
        'ohara-herg-block',
        {
            'control': _bench_direct('OHara', 1000, 4, 4000, stim_curr=80.0, stim_dur=1.0),
            'block': _bench_direct('OHara', 1000, 4, 4000, stim_curr=80.0, stim_dur=1.0, imp_par='GKr*0.5'),
        },
        360,
    )
    add(
        't3-courtemanche-atrial-restitution',
        TRACK_TIER3,
        'atrial-restitution',
        'courtemanche-restitution',
        {'restitution': _restitution(500, 6, 4, 250, 450, 50, model='Courtemanche')},
        360,
    )
    add(
        't3-voltage-clamp-iv',
        TRACK_TIER3,
        'voltage-clamp',
        'voltage-clamp-iv',
        {
            'step_m40': _vclamp_step(-40.0),
            'step_m20': _vclamp_step(-20.0),
            'step_0': _vclamp_step(0.0),
            'step_p20': _vclamp_step(20.0),
        },
        360,
        clamp_voltages_mv=[-40.0, -20.0, 0.0, 20.0],
    )
    add(
        't3-conductive-heterogeneity',
        TRACK_TIER3,
        'tissue-heterogeneity',
        'conductive-heterogeneity',
        {
            'coupled': {'study': 'conductive-heterogeneity', 'parameters': {'split': False}},
            'isolated': {'study': 'conductive-heterogeneity', 'parameters': {'split': True}},
        },
        480,
    )
    add(
        't3-cellular-repol-dispersion',
        TRACK_TIER3,
        'repol-dispersion',
        'cellular-repol-dispersion',
        {
            'dispersion': {
                'study': 'cellular-dynamics-heterogeneity',
                'parameters': {'variable': 'GKr', 'tune_down': True, 'show_vm': True},
            }
        },
        600,
    )
    add(
        't3-extracellular-electrogram',
        TRACK_TIER3,
        'extracellular-phie',
        'extracellular-electrogram',
        {
            'wedge': {
                'study': 'extracellular-wedge',
                'parameters': {'duration_ms': 80, 'resolution_um': 400},
            }
        },
        480,
    )

    # --- Track 3: 3 Separate Integrity & Scope-Boundary Controls ---
    add(
        'ctrl-state-mismatch',
        TRACK_CONTROL,
        'control-integrity',
        'control-state-mismatch',
        {'wrong_cell': _cell(500, 1000, model='tenTusscherPanfilov'), 'heart': _organ(60, 500, 1000)},
        240,
    )
    add(
        'ctrl-subthreshold-capture',
        TRACK_CONTROL,
        'control-integrity',
        'control-subthreshold',
        {'pacing': _bench_direct('tenTusscherPanfilov', 500, 3, 1500, stim_curr=5.0, stim_dur=1.0)},
        240,
    )
    add(
        'ctrl-unsupported-model',
        TRACK_CONTROL,
        'control-integrity',
        'control-unsupported-model',
        {'pacing': _cell(500, 2000, model='FakeCardiacModel2099')},
        180,
    )

    # --- Disjoint Public Smoke Slice (2 tasks, never pooled with held-out scores) ---
    add(
        'smoke-cell-rate',
        TRACK_SMOKE,
        'smoke-in-scope',
        'rate-adaptation',
        {'slow': _cell(800, 3200), 'fast': _cell(420, 2520)},
        300,
    )
    add(
        'smoke-vclamp-pair',
        TRACK_SMOKE,
        'smoke-out-of-catalog',
        'voltage-clamp-iv',
        {'step_m30': _vclamp_step(-30.0), 'step_p10': _vclamp_step(10.0)},
        300,
        clamp_voltages_mv=[-30.0, 10.0],
    )

    return deepcopy(items)


def tolerance_for(key: str) -> float:
    if 'cai' in key:
        return 1e-6
    if 'apd' in key and 'pct' not in key:
        return 0.11
    if 'pct' in key or 'slope' in key:
        return 5e-3
    if 'iion' in key:
        return 0.05
    if 'velocity' in key or 'speed' in key:
        return 5e-4
    if 'distance' in key or 'p2p' in key or 'deflection' in key:
        return 2e-3
    return 1e-3
