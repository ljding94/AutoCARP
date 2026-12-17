"""Source-bound curves, activation maps and saved-frame movies for study reports.

Invoked in the configured scientific Python, shared by CLI and MCP. These are
views of recorded outputs, not independent numerical or physiological acceptance.
"""
import argparse
import csv
import json
from pathlib import Path

from autocarp.science import (ScienceError, activation_times, cv_summary,
                             fingerprint, igb_info, read_points, restitution_summary)


def _fresh(prefix, suffixes):
    prefix = Path(prefix).resolve()
    if any(prefix.with_suffix('.' + s).exists() for s in suffixes):
        raise ScienceError('Visualization output exists; choose a fresh prefix')
    prefix.parent.mkdir(parents=True, exist_ok=True)
    return prefix


def _spatial(path, options):
    import numpy as np
    if options.get('coordinate_unit') not in ('um', 'mm'):
        raise ScienceError('Explicit mesh coordinate_unit um or mm is required')
    info = igb_info(path)
    if info['quantity_unit'] != 'mV':
        raise ScienceError('Spatial voltage visualization requires mV')
    points_path = Path(options['points_path'])
    points = np.asarray(read_points(points_path), dtype=float)
    if len(points) != info['nodes']:
        raise ScienceError('Field and mesh node counts differ')
    endian = '<' if info['header']['systeme'] == 'little_endian' else '>'
    dtype = endian + ('f4' if info['sample_bytes'] == 4 else 'f8')
    values = np.fromfile(path, dtype=dtype, offset=1024).reshape(info['frames'], info['nodes'])
    if not np.isfinite(values).all():
        raise ScienceError('Spatial field contains nonfinite voltage')
    selected = np.sort(np.random.default_rng(14).choice(len(points), min(8000, len(points)), replace=False))
    factor = .001 if options['coordinate_unit'] == 'um' else 1
    return info, points[selected] * factor, values[:, selected], selected, fingerprint(points_path)


def create_visualization(operation, path, options):
    import numpy as np
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation, PillowWriter
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 10, 'pdf.fonttype': 42})
    path = Path(path).resolve()
    suffixes = ('png', 'pdf', 'csv', 'json', 'gif') if operation == 'animate' else ('png', 'pdf', 'csv', 'json')
    prefix = _fresh(options['output_prefix'], suffixes)
    result = {'operation': operation, 'source': fingerprint(path),
              'scientific_verification': 'not_performed', 'artifacts': {}}
    rows = []
    if operation in ('plot-restitution', 'plot-cv'):
        fig, ax = plt.subplots(figsize=(7, 3.8), layout='constrained')
        if operation == 'plot-restitution':
            measured = restitution_summary(path)
            captured = [r for r in measured['rows'] if r['prematurity'] == 'P']
            if not captured:
                ax.text(.5,.5,'No captured S2 responses\nNo measured DI–APD curve available',ha='center',va='center',transform=ax.transAxes)
                result.update(outcome='no_captured_s2',captured_s2_beats=0,warning='No curve was inferred; empty CSV contains no fabricated responses.')
            x = [r['di_ms'] for r in captured]; y = [r['apd90_ms'] for r in captured]
            labels = ['preceding_di_ms', 'apd90_ms']
            ax.set(xlabel='Preceding DI (ms)', ylabel='APD90 (ms)', title='Captured S2 restitution')
            result['definition'] = 'Captured P rows only; APD(n) versus preceding DI(n-1), pinned table column 6.'
        else:
            measured = cv_summary(path)
            data = np.loadtxt(path, ndmin=2)
            if data.shape[1] != 4 or not np.isfinite(data).all():
                raise ScienceError('Invalid tuneCV calibration table')
            history = path.parent/'table.dat'
            if history.is_file():
                lines = [line.split() for line in history.read_text().splitlines() if line.strip()]
                if not lines or 'CV' not in lines[0]:
                    raise ScienceError('Calibration history needs an explicit CV column')
                column = lines[0].index('CV')
                try: y = [float(row[column]) for row in lines[1:]]
                except (ValueError, IndexError) as error: raise ScienceError('Invalid calibration history CV values') from error
                if not y or not all(np.isfinite(value) and value > 0 for value in y):
                    raise ScienceError('Calibration history requires positive finite CV values')
                x = list(range(len(y)))
                result.update(history_source=fingerprint(history), history_rows_count=len(y), history_velocities_m_per_s=y)
                ax.set(xlabel='Calibration iteration (zero-based)', ylabel='Conduction speed (m/s)', title='Recorded conductivity calibration history')
                result['definition'] = 'CV column of table.dat in recorded zero-based iteration order; final conductivities come from results.dat.'
                labels = ['calibration_iteration', 'speed_m_per_s']
            else:
                x = list(range(1, len(data) + 1)); y = data[:, 0].tolist()
                labels = ['recorded_summary_row', 'speed_m_per_s']
                ax.set(xlabel='Recorded summary row', ylabel='Conduction speed (m/s)', title='Recorded calibration result')
                result['definition'] = 'Summary rows only; iteration history was not available.'
            if 'target_m_per_s' in options:
                target = float(options['target_m_per_s'])
                if not np.isfinite(target) or target <= 0: raise ScienceError('Target must be positive and finite')
                ax.axhline(target, color='#b65638', linestyle='--', label=f'Target {target:g} m/s'); ax.legend()
                result['target_m_per_s'] = target
        ax.plot(x, y, 'o-', color='#187d73', linewidth=1.5, markersize=5)
        ax.spines[['top', 'right']].set_visible(False)
        rows = list(zip(x, y))
    elif operation in ('plot-activation', 'animate'):
        info, xyz, voltage, selected, geometry = _spatial(path, options)
        result.update(geometry=geometry, coordinate_unit=options['coordinate_unit'],
                      display_coordinate_unit='mm', sample_seed=14, selected_node_ids=selected.tolist(),
                      selection='Uniform sample of recorded mesh nodes; volume point cloud, not an epicardial surface.',
                      field_clock={key:info[key] for key in ('time_start_ms','time_step_ms','time_end_ms','frames')})
        fig = plt.figure(figsize=(8, 5.2), layout='constrained')
        ax = fig.add_subplot(projection='3d'); ax.view_init(20, -65)
        ax.set(xlabel='x (mm)', ylabel='y (mm)', zlabel='z (mm)')
        extent = np.ptp(xyz, axis=0); ax.set_box_aspect(np.maximum(extent, max(extent.max(), 1) * .02))
        size = 3 if len(selected) > 5000 else 7
        if operation == 'plot-activation':
            threshold = float(options.get('threshold_mv', 0))
            activation = activation_times(path, threshold)
            values = np.asarray([np.nan if activation['activation_ms'][i] is None else activation['activation_ms'][i] for i in selected])
            inactive = ~np.isfinite(values)
            if inactive.any(): ax.scatter(*xyz[inactive].T, color='#c3cbd0', s=size, alpha=.35)
            if (~inactive).any():
                cloud = ax.scatter(*xyz[~inactive].T, c=values[~inactive], cmap='viridis', s=size,
                                   vmin=info['time_start_ms'], vmax=info['time_end_ms'])
                fig.colorbar(cloud, ax=ax, shrink=.65, pad=.08, label='First upward crossing (ms)')
            ax.set_title(f'Activation at {threshold:g} mV; gray nodes never crossed')
            rows = [(int(n), *xyz[j].tolist(), None if inactive[j] else float(values[j])) for j,n in enumerate(selected)]
            labels = ['node', 'x_mm', 'y_mm', 'z_mm', 'activation_ms']
            result.update(threshold_mv=threshold, activated_nodes=activation['activated_nodes'],
                          unactivated_nodes=activation['unactivated_nodes'], definition=activation['definition'])
        else:
            step = options.get('frame_stride', 1)
            fps = options.get('fps', 10)
            if isinstance(step,bool) or not isinstance(step,int) or step < 1:
                raise ScienceError('frame_stride must be a positive integer')
            if isinstance(fps,bool) or not isinstance(fps,(int,float)) or not np.isfinite(fps) or not 0 < fps <= 30:
                raise ScienceError('fps must be in (0,30]')
            indices = list(range(0, info['frames'], step))
            if len(indices) > 1200: raise ScienceError('Use explicit frame_stride for more than 1200 saved frames')
            times = [info['time_start_ms'] + i * info['time_step_ms'] for i in indices]
            cloud = ax.scatter(*xyz.T, c=voltage[0], s=size, cmap='plasma', vmin=-90, vmax=40)
            fig.colorbar(cloud, ax=ax, shrink=.65, pad=.08, label='Vm (mV)')
            title = ax.set_title(f'Recorded voltage - {times[0]:g} ms')
            def update(j):
                cloud.set_array(voltage[indices[j]])
                title.set_text(f'Recorded voltage - {times[j]:g} ms')
                return cloud, title
            FuncAnimation(fig, update, frames=len(indices), interval=1000/fps).save(prefix.with_suffix('.gif'), writer=PillowWriter(fps=fps), dpi=90)
            update(len(indices)-1)
            labels = ['source_frame', 'time_ms']; rows = list(zip(indices, times))
            result.update(recorded_frame_indices=indices, recorded_times_ms=times, playback_fps=fps,
                          definition='Saved Vm frames only, no temporal/spatial interpolation. Poster shows last selected frame.')
        fig.supxlabel('Recorded simulation outputs; point cloud. Scientific and physiological acceptance are separate.', fontsize=8)
    else:
        raise ScienceError(f'Unknown visualization operation {operation!r}')
    fig.savefig(prefix.with_suffix('.png'), dpi=150)
    fig.savefig(prefix.with_suffix('.pdf'))
    plt.close(fig)
    with prefix.with_suffix('.csv').open('w') as stream:
        writer = csv.writer(stream); writer.writerow(labels); writer.writerows(rows)
    result['artifacts'] = {s:fingerprint(prefix.with_suffix('.'+s)) for s in suffixes if s != 'json'}
    prefix.with_suffix('.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation'); parser.add_argument('path'); parser.add_argument('options')
    args = parser.parse_args()
    print(json.dumps(create_visualization(args.operation, args.path, json.loads(args.options)), allow_nan=False))
