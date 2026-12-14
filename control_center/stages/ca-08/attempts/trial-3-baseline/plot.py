#!/usr/bin/env python3
"""Plot frame-zero tissue Vm maps and a node Vm trace from actual IGB output.

Run with the configured simulator Python:
/Users/ldq/opencarp-v20.0/venv_carputils/bin/python plot.py
"""
from pathlib import Path
import argparse
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from inspect_outputs import read_igb


def load_points(pattern):
    matches = sorted(Path('.').glob(pattern))
    if len(matches) != 1:
        raise RuntimeError(f'Expected one mesh points file for {pattern}, got {matches}')
    with matches[0].open() as f:
        n = int(f.readline())
        pts = np.loadtxt(f, max_rows=n)
    return pts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default='original')
    ap.add_argument('--output', default='figures.png')
    ap.add_argument('--node', type=int, default=1300,
                    help='Zero-based node index for voltage trace (default: center)')
    args = ap.parse_args()
    root = Path(args.root)

    pts = load_points(str(root / 'default/meshes/*/block.pts'))
    x_um, y_um = pts[:, 0], pts[:, 1]
    # The 2601 nodes form a regular 51 x 51 grid at 200 um spacing.
    nx = len(np.unique(x_um))
    ny = len(np.unique(y_um))
    if nx * ny != len(pts):
        raise RuntimeError(f'Unexpected mesh layout: {nx} x {ny} != {len(pts)}')
    order = np.lexsort((x_um, y_um))
    xgrid = x_um[order].reshape(ny, nx) / 1000.0
    ygrid = y_um[order].reshape(ny, nx) / 1000.0

    fig, axes = plt.subplots(2, 2, figsize=(11, 8.5))
    for row, variant in enumerate(('default', 'sv_init')):
        _, vm = read_igb(root / variant / 'tissue/vm.igb')
        _, cai = read_igb(root / variant / 'tissue/Cai.igb')
        frame0 = vm[0][order].reshape(ny, nx)
        pcm = axes[row, 0].pcolormesh(xgrid, ygrid, frame0, shading='auto', cmap='viridis')
        axes[row, 0].set_aspect('equal')
        axes[row, 0].set_xlabel('x (mm)')
        axes[row, 0].set_ylabel('y (mm)')
        axes[row, 0].set_title(f'{variant}: frame-zero tissue Vm')
        cb = fig.colorbar(pcm, ax=axes[row, 0])
        cb.set_label('Vm (mV)')
        axes[row, 0].text(
            0.02, 0.98,
            f'min={frame0.min():.6f} mV\nmax={frame0.max():.6f} mV\nCai={cai[0,0]:.6f} µM',
            transform=axes[row, 0].transAxes, va='top', ha='left',
            bbox=dict(facecolor='white', alpha=0.85, edgecolor='none'))

        t = np.arange(vm.shape[0]) * 1.0
        axes[row, 1].plot(t, vm[:, args.node], color='tab:blue', lw=1.8)
        axes[row, 1].set_xlabel('Time (ms)')
        axes[row, 1].set_ylabel('Vm (mV)')
        axes[row, 1].set_title(f'{variant}: node {args.node} voltage trace')
        axes[row, 1].grid(alpha=0.25)
        axes[row, 1].text(
            0.98, 0.95, f'frame 0: {vm[0, args.node]:.6f} mV',
            transform=axes[row, 1].transAxes, va='top', ha='right',
            bbox=dict(facecolor='white', alpha=0.85, edgecolor='none'))

    fig.suptitle('DrouhardRoberge tissue: default vs. paced-cell saved-state initialization', fontsize=14)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(args.output, dpi=180)
    print(f'Wrote {args.output} from {root} (node {args.node})')


if __name__ == '__main__':
    main()
