#!/usr/bin/env python3
"""Plot tissue Vm map and node voltage trace from actual simulation outputs.

Uses the configured simulator Python:
  /Users/ldq/opencarp-v20.0/venv_carputils/bin/python plot.py
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts"))
from igb_reader import igb_data

WS = os.path.dirname(os.path.abspath(__file__))
PY = "/Users/ldq/opencarp-v20.0/venv_carputils/bin/python"


def sim_dir(parent, variant):
    tag = "None" if variant == "default" else "sv_init"
    return os.path.join(WS, parent, variant,
                        f"2026-12-14_DrouhardRoberge_init-method_{tag}_np1")


def mesh_pts(parent, variant):
    import glob
    hits = glob.glob(os.path.join(WS, parent, variant, "meshes", "*", "block.pts"))
    assert len(hits) == 1, hits
    with open(hits[0]) as f:
        n = int(f.readline())
        pts = np.array([list(map(float, f.readline().split())) for _ in range(n)])
    return pts  # micrometers


def find_node(pts, x_um, y_um):
    d = (pts[:, 0] - x_um) ** 2 + (pts[:, 1] - y_um) ** 2
    return int(np.argmin(d))


def main():
    parent = "original"
    pts = mesh_pts(parent, "sv_init")
    x_mm = pts[:, 0] / 1000.0
    y_mm = pts[:, 1] / 1000.0

    _, vm_def = igb_data(os.path.join(sim_dir(parent, "default"), "vm.igb"))
    _, vm_sv = igb_data(os.path.join(sim_dir(parent, "sv_init"), "vm.igb"))

    # Left-mid region near stimulus electrode: x=0..0.5mm, y=4.75..5.25mm (from run.py)
    node = find_node(pts, 250.0, 5000.0)
    print(f"selected node {node} at x={pts[node,0]} um, y={pts[node,1]} um")

    # time axis: 51 frames over 50 ms -> 1 ms spacing
    nt = vm_def.shape[0]
    t_ms = np.arange(nt) * (50.0 / (nt - 1))

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    # Panel A: frame-zero Vm maps for both variants
    vmin = min(vm_def[0].min(), vm_sv[0].min())
    vmax = max(vm_def[0].max(), vm_sv[0].max())
    for ax, data, title in (
        (axes[0], vm_def, "default (frame 0)"),
        (axes[1], vm_sv, "sv_init (frame 0)"),
    ):
        sc = ax.scatter(x_mm, y_mm, c=data[0], s=18, cmap="viridis",
                        vmin=vmin, vmax=vmax, marker="s")
        ax.set_title(title)
        ax.set_xlabel("x (mm)")
        ax.set_ylabel("y (mm)")
        ax.set_aspect("equal")
        fig.colorbar(sc, ax=ax, label="Vm (mV)")

    fig.suptitle("Tissue membrane voltage at t = 0 ms (DrouhardRoberge, 10x10 mm)")
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(os.path.join(WS, "figures.png"), dpi=150)
    plt.close(fig)

    # Second figure: node voltage trace
    fig2, ax2 = plt.subplots(figsize=(7, 4.5))
    ax2.plot(t_ms, vm_def[:, node], label="default", lw=2)
    ax2.plot(t_ms, vm_sv[:, node], label="sv_init", lw=2, ls="--")
    ax2.set_xlabel("time (ms)")
    ax2.set_ylabel("Vm (mV)")
    ax2.set_title(f"Node {node} Vm trace (x={pts[node,0]/1000:.2f} mm, "
                  f"y={pts[node,1]/1000:.2f} mm)")
    ax2.legend()
    ax2.grid(alpha=0.3)
    fig2.tight_layout()
    fig2.savefig(os.path.join(WS, "node_trace.png"), dpi=150)
    plt.close(fig2)

    # append trace panel into figures.png as combined output
    fig3, axes3 = plt.subplots(1, 2, figsize=(12, 5))
    for ax, data, title in (
        (axes3[0], vm_def, "default"),
        (axes3[1], vm_sv, "sv_init"),
    ):
        sc = ax.scatter(x_mm, y_mm, c=data[0], s=18, cmap="viridis",
                        vmin=vmin, vmax=vmax, marker="s")
        ax.set_title(f"Vm map, t=0 ms: {title}")
        ax.set_xlabel("x (mm)"); ax.set_ylabel("y (mm)")
        ax.set_aspect("equal")
        fig3.colorbar(sc, ax=ax, label="Vm (mV)")
    fig3.tight_layout()
    fig3.savefig(os.path.join(WS, "figures.png"), dpi=150)
    plt.close(fig3)

    # Final combined figure: map + trace
    fig4 = plt.figure(figsize=(13, 5))
    axm = fig4.add_subplot(1, 2, 1)
    sct = axm.scatter(x_mm, y_mm, c=vm_sv[0], s=22, cmap="viridis", marker="s")
    axm.plot(pts[node, 0] / 1000.0, pts[node, 1] / 1000.0, "r*", ms=14,
             label=f"node {node}")
    axm.set_title("sv_init Vm map, t = 0 ms")
    axm.set_xlabel("x (mm)"); axm.set_ylabel("y (mm)")
    axm.set_aspect("equal"); axm.legend(loc="upper right")
    fig4.colorbar(sct, ax=axm, label="Vm (mV)")

    axt = fig4.add_subplot(1, 2, 2)
    axt.plot(t_ms, vm_def[:, node], label="default", lw=2)
    axt.plot(t_ms, vm_sv[:, node], label="sv_init", lw=2, ls="--")
    axt.set_xlabel("time (ms)"); axt.set_ylabel("Vm (mV)")
    axt.set_title(f"Node {node} voltage trace")
    axt.legend(); axt.grid(alpha=0.3)
    fig4.suptitle("DrouhardRoberge tissue initialization comparison")
    fig4.tight_layout(rect=(0, 0, 1, 0.94))
    fig4.savefig(os.path.join(WS, "figures.png"), dpi=150)
    plt.close(fig4)
    print("wrote", os.path.join(WS, "figures.png"))


if __name__ == "__main__":
    main()
