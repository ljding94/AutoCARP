#!/usr/bin/env python
"""Plot a frame-zero Vm map and a node Vm trace from actual IGB output.

Run with the configured simulator Python:
  /Users/ldq/opencarp-v20.0/venv_carputils/bin/python plot.py
"""
import os
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.tri import Triangulation
from carputils.carpio import igb

ROOT = os.path.dirname(os.path.abspath(__file__))
RUN = os.path.join(ROOT, 'original')
NODE = 1300  # central node of the 51 x 51 grid


def read_mesh(base):
    pts = np.loadtxt(base + '.pts', skiprows=1)
    # 2D quad elements: first token is element type ('Qd'), then 4 node
    # indices, then the region tag.
    elem = np.loadtxt(base + '.elem', dtype=int, skiprows=1, usecols=(1, 2, 3, 4))
    return pts, elem


def main():
    mesh_dir = os.path.join(RUN, 'sv_init', 'meshes')
    mesh_base = os.path.join(mesh_dir, os.listdir(mesh_dir)[0], 'block')
    pts, elem = read_mesh(mesh_base)
    vm, hdr, times = igb.read(os.path.join(RUN, 'sv_init', 'tissue', 'vm.igb'))
    vm_default, _, _ = igb.read(os.path.join(RUN, 'default', 'tissue', 'vm.igb'))

    # Split quads into triangles for tripcolor.
    quads = elem[:, 0:4]
    tri = np.vstack([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]])
    x, y = pts[:, 0] / 1000.0, pts[:, 1] / 1000.0  # um -> mm

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5))
    ax = axes[0]
    tpc = ax.tripcolor(Triangulation(x, y, tri), vm[:, 0], shading='gouraud',
                      cmap='viridis')
    ax.set_aspect('equal')
    ax.set_xlabel('x (mm)')
    ax.set_ylabel('y (mm)')
    ax.set_title('sv_init tissue $V_m$ at t = 0 ms')
    cb = fig.colorbar(tpc, ax=ax)
    cb.set_label('$V_m$ (mV)')

    ax = axes[1]
    ax.plot(times, vm_default[NODE, :], label='default', lw=1.8)
    ax.plot(times, vm[NODE, :], label='sv_init', lw=1.8)
    ax.set_xlabel('time (ms)')
    ax.set_ylabel('$V_m$ (mV)')
    ax.set_title('Node {} voltage trace'.format(NODE))
    ax.legend()
    ax.grid(True, alpha=0.3)

    fig.tight_layout()
    out = os.path.join(ROOT, 'figures.png')
    fig.savefig(out, dpi=150)
    print(out)
    print('frame-zero Vm map:', vm[:, 0].min(), vm[:, 0].max(), hdr.get('unites'))
    print('trace node:', NODE, 'coordinates um:', pts[NODE], 'samples:', len(times))


if __name__ == '__main__':
    main()
