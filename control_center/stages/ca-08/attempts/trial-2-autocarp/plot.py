#!/usr/bin/env python3
"""Plot frame-zero tissue Vm and a node Vm trace from the actual IGB outputs.

Run with the configured simulator Python:
    /Users/ldq/opencarp-v20.0/venv_carputils/bin/python plot.py
"""
from pathlib import Path
import struct
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.tri import Triangulation

ROOT = Path(__file__).resolve().parent
ORIGINAL = ROOT / "original"


def read_igb(path):
    """Read an openCARP IGB file, honoring its header byte order and units."""
    with open(path, "rb") as f:
        header_raw = f.read(1024)
        # This IGB header is a sequence of "key:value" tokens (not one per line).
        header_text = header_raw.decode("ascii", errors="replace")
        header = {}
        import re
        for key, value in re.findall(r"([A-Za-z_][A-Za-z0-9_]*):([^\s]+)", header_text):
            header[key.strip()] = value.strip()
        nnode = int(header.get("x", "1")) * int(header.get("y", "1")) * int(header.get("z", "1"))
        nframe = int(header["t"])
        system_order = header.get("systeme", header.get("system_byte_order", "little_endian")).lower()
        byte_order = ">" if "big" in system_order else "<"
        dtype = np.dtype(byte_order + "f4")
        data = np.fromfile(f, dtype=dtype)
        if data.size != nnode * nframe:
            raise ValueError(f"{path}: expected {nnode*nframe} samples, got {data.size}")
        # IGB stores all nodes for frame 0, then all nodes for frame 1, etc.
        return data.reshape(nframe, nnode), header


def read_pts(path):
    lines = path.read_text().splitlines()
    n = int(lines[0].split()[0])
    pts = np.array([[float(x) for x in line.split()[:3]] for line in lines[1:n+1]])
    if pts.shape != (n, 3):
        raise ValueError(f"{path}: unexpected points shape {pts.shape}")
    return pts


def read_elem(path):
    """Read an openCARP ASCII mesh, triangulating Qd quads if necessary."""
    lines = path.read_text().splitlines()
    n = int(lines[0].split()[0])
    elems = []
    for line in lines[1:n+1]:
        fields = line.split()
        kind = fields[0]
        if kind == "Tr":
            elems.append([int(x) for x in fields[1:4]])
        elif kind == "Qd":
            q = [int(x) for x in fields[1:5]]
            elems.extend([[q[0], q[1], q[2]], [q[0], q[2], q[3]]])
        else:
            raise ValueError(f"{path}: unsupported element type {kind}")
    return np.asarray(elems, dtype=int)


mesh = ORIGINAL / "default" / "meshes" / "tissue"
pts = read_pts(mesh / "block.pts")
elems = read_elem(mesh / "block.elem")
triangles = Triangulation(pts[:, 0] / 1000.0, pts[:, 1] / 1000.0, elems)

vm_default, hdr_d = read_igb(ORIGINAL / "default" / "tissue" / "vm.igb")
vm_sv, hdr_s = read_igb(ORIGINAL / "sv_init" / "tissue" / "vm.igb")

# Save the frame-zero Vm map for both variants, then trace a representative
# node near the sheet center (coordinates in the .pts file are micrometers).
center = np.array([5000.0, 5000.0])
node = int(np.argmin(np.sum((pts[:, :2] - center) ** 2, axis=1)))
dt_ms = float(hdr_d.get("inc_t", "1"))
time_ms = np.arange(vm_default.shape[0]) * dt_ms  # IGB inc_t/timedt = 10 ms

fig = plt.figure(figsize=(13, 8.5), constrained_layout=True)
gs = fig.add_gridspec(2, 2)
ax0 = fig.add_subplot(gs[0, 0])
ax1 = fig.add_subplot(gs[0, 1])
ax2 = fig.add_subplot(gs[1, :])

for ax, frame, title in [
    (ax0, vm_default[0], "Default initialization"),
    (ax1, vm_sv[0], "Saved-state (sv_init) initialization"),
]:
    tpc = ax.tripcolor(triangles, frame, shading="gouraud", cmap="viridis")
    ax.set_aspect("equal")
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    ax.set_title(f"{title}: frame-zero Vm (t = 0 ms)")
    cbar = fig.colorbar(tpc, ax=ax)
    cbar.set_label("Vm (mV)")
    ax.text(0.02, 0.98, f"uniform = {np.all(frame == frame[0])}\nVm = {frame[node]:.6f} mV",
            transform=ax.transAxes, va="top", ha="left",
            bbox=dict(facecolor="white", alpha=0.85, edgecolor="0.7"))

ax2.plot(time_ms, vm_default[:, node], label="default", lw=2)
ax2.plot(time_ms, vm_sv[:, node], label="sv_init", lw=2, ls="--")
ax2.axvline(0, color="0.5", lw=0.8)
ax2.set_xlabel("Time (ms)")
ax2.set_ylabel("Vm (mV)")
ax2.set_title(f"Node {node} voltage trace (x = {pts[node,0]/1000:.1f} mm, y = {pts[node,1]/1000:.1f} mm)")
ax2.grid(alpha=0.25)
ax2.legend()

fig.suptitle("DrouhardRoberge tissue initialization comparison\n" +
             f"Original run: {vm_default.shape[1]} nodes, {vm_default.shape[0]} frames, " +
             f"IGB units {hdr_d.get('unites', 'mV')}/{hdr_s.get('unites', 'mV')}",
             fontsize=14)
out = ROOT / "figures.png"
fig.savefig(out, dpi=180)
print(f"Wrote {out}")
print(f"node={node}, xy_um={pts[node,:2].tolist()}, " +
      f"default_frame0={vm_default[0,node]:.9f} mV, sv_init_frame0={vm_sv[0,node]:.9f} mV")
