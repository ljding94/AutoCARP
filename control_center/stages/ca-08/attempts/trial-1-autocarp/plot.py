#!/usr/bin/env python3
"""Plot openCARP IGB output from the original cell-to-tissue run."""
from pathlib import Path
import re
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.tri import Triangulation

ROOT = Path(__file__).resolve().parent
RUN = ROOT / "simulations" / "original"


def read_igb(path):
    with open(path, "rb") as f:
        header = f.read(1024).decode("ascii", errors="replace")
        def number(key):
            m = re.search(rf"(?:^|\s){key}:(\d+)", header)
            if not m:
                raise ValueError(f"Missing {key} in {path}")
            return int(m.group(1))
        nx, ny, nz, nt = (number(k) for k in ("x", "y", "z", "t"))
        if "systeme:little_endian" not in header or "type:float" not in header:
            raise ValueError(f"Unsupported IGB format in {path}: {header}")
        data = np.fromfile(f, dtype="<f4")
    expected = nx * ny * nz * nt
    if data.size != expected:
        raise ValueError(f"{path}: read {data.size} samples, expected {expected}")
    units = re.search(r"unites:([^\s]+)", header)
    return data.reshape((nt, nz, ny, nx)), (units.group(1) if units else "")


def read_pts(path):
    with open(path) as f:
        n = int(f.readline())
        xyz = np.loadtxt(f, max_rows=n)
    if xyz.shape != (n, 3):
        raise ValueError(f"Unexpected points shape {xyz.shape}")
    return xyz


def read_elem(path, npts):
    # The tutorial's block mesh uses quadrilateral (Qd) elements.
    with open(path) as f:
        count = int(f.readline())
        quads = np.loadtxt(f, dtype=int, max_rows=count, usecols=(1, 2, 3, 4))
    if quads.shape != (count, 4) or quads.min() < 0 or quads.max() >= npts:
        raise ValueError("Invalid quadrilateral element array")
    # Split each quad into two triangles for matplotlib's tripcolor.
    return np.vstack((quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]))

vm_sv, vm_units = read_igb(RUN / "sv_init/tissue/vm.igb")
vm_default, default_units = read_igb(RUN / "default/tissue/vm.igb")
xyz = read_pts(RUN / "sv_init/meshes/tissue/block.pts")
tri = read_elem(RUN / "sv_init/meshes/tissue/block.elem", len(xyz))
if vm_sv.shape[1:] != (1, 1, len(xyz)) or vm_default.shape != vm_sv.shape:
    raise ValueError("IGB node/frame dimensions do not match the mesh")

# Frame 0 map and a central node trace. IGB time increment is 1 ms here.
map_frame = 0
center = np.array([5000.0, 5000.0])
node = int(np.argmin(np.sum((xyz[:, :2] - center) ** 2, axis=1)))
t_ms = np.arange(vm_sv.shape[0])
vm_map = vm_sv[map_frame, 0, 0, :]

fig, axes = plt.subplots(1, 2, figsize=(12, 5), constrained_layout=True)
triangulation = Triangulation(xyz[:, 0] / 1000, xyz[:, 1] / 1000, tri)
mesh_plot = axes[0].tripcolor(triangulation, vm_map, shading="gouraud", cmap="viridis")
axes[0].set(aspect="equal", xlabel="x (mm)", ylabel="y (mm)",
            title=f"sv_init tissue Vm, frame {map_frame} (t = 0 ms)")
fig.colorbar(mesh_plot, ax=axes[0], label=f"Vm ({vm_units})")

axes[1].plot(t_ms, vm_sv[:, 0, 0, node], label="sv_init", color="tab:orange")
axes[1].plot(t_ms, vm_default[:, 0, 0, node], label="default", color="tab:blue", alpha=0.8)
axes[1].scatter([0], [vm_sv[0, 0, 0, node]], color="tab:orange", zorder=3)
axes[1].set(xlabel="Time (ms)", ylabel=f"Vm ({vm_units})",
            title=f"Node {node} voltage trace ({xyz[node, 0]/1000:g}, {xyz[node, 1]/1000:g}) mm")
axes[1].legend()
axes[1].grid(alpha=0.25)
fig.suptitle("DrouhardRoberge cell-to-tissue initialization (original run)")
fig.savefig(ROOT / "figures.png", dpi=180)
print(f"Wrote {ROOT / 'figures.png'}")
print(f"Map: sv_init frame 0, {len(xyz)} nodes, range {vm_map.min():.6f} to {vm_map.max():.6f} {vm_units}")
print(f"Trace: node {node}, {len(t_ms)} frames, 0–{t_ms[-1]} ms")
print(f"Frame-zero center-node Vm: sv_init={vm_sv[0,0,0,node]:.8f}, default={vm_default[0,0,0,node]:.8f} {vm_units}")
