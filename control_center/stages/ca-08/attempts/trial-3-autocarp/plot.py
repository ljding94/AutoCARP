#!/usr/bin/env python3
"""Plot frame-zero tissue Vm and a node Vm trace from the original IGB outputs."""
from pathlib import Path
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent
RUN = ROOT / "simulations" / "original"


def read_igb(path):
    """Read an openCARP IGB file, honoring its ASCII header and byte order."""
    raw = path.read_bytes()
    if len(raw) < 1024:
        raise ValueError(f"{path}: truncated IGB header")
    header = raw[:1024].split(b"\0", 1)[0].decode("ascii")
    fields = dict(re.findall(r"(\w+):([^\s]+)", header))
    nx, ny, nz, nt = (int(fields[k]) for k in ("x", "y", "z", "t"))
    if fields.get("type") != "float":
        raise ValueError(f"{path}: unsupported IGB type {fields.get('type')}")
    byte_order = fields.get("systeme")
    dtype = {"little_endian": "<f4", "big_endian": ">f4"}.get(byte_order)
    if dtype is None:
        raise ValueError(f"{path}: unsupported byte order {byte_order}")
    count = nx * ny * nz * nt
    data = np.frombuffer(raw, dtype=dtype, count=count, offset=1024)
    if data.size != count:
        raise ValueError(f"{path}: expected {count} samples, got {data.size}")
    # openCARP stores all nodes for a frame together, then the next frame.
    return data.reshape(nt, nx * ny * nz), fields


def read_pts(path):
    lines = path.read_text().splitlines()
    n = int(lines[0].strip())
    xyz = np.loadtxt(lines[1:1 + n], dtype=float, ndmin=2)
    if xyz.shape != (n, 3):
        raise ValueError(f"{path}: expected {n} XYZ coordinates, got {xyz.shape}")
    return xyz


def read_parameter(path, name):
    match = re.search(rf"^{re.escape(name)}\s*=\s*(\S+)", path.read_text(), re.MULTILINE)
    if match is None:
        raise ValueError(f"{path}: parameter {name} not found")
    return float(match.group(1))


vm, vm_header = read_igb(RUN / "default" / "tissue" / "vm.igb")
cai, cai_header = read_igb(RUN / "sv_init" / "tissue" / "Cai.igb")
xyz = read_pts(RUN / "default" / "meshes" / "tissue" / "block.pts")
assert vm.shape == cai.shape == (51, 2601)
assert vm_header["unites"] == "mV" and cai_header["unites"] == "uM"
assert vm_header["unites_t"] == cai_header["unites_t"] == "ms"

# The stimulus is applied at the lower-left edge. Choose the closest node to
# that corner for a trace with a substantial voltage excursion.
node = int(np.argmin(np.linalg.norm(xyz[:, :2] - xyz[:, :2].min(axis=0), axis=1)))
# IGB dim_t is the final output time, not the spacing between frames.
# Read the actual output interval from the resolved simulation parameters.
tissue_parameters = RUN / "default" / "tissue" / "parameters.par"
output_interval_ms = read_parameter(tissue_parameters, "timedt")
time_ms = np.arange(vm.shape[0], dtype=float) * output_interval_ms

fig, axes = plt.subplots(1, 2, figsize=(11, 4.5), constrained_layout=True)
scatter = axes[0].scatter(
    xyz[:, 0] / 1000.0, xyz[:, 1] / 1000.0, c=vm[0], s=12,
    cmap="viridis", marker="s", linewidths=0,
)
axes[0].set(title="Default initialization: tissue Vm at frame zero",
            xlabel="x (mm)", ylabel="y (mm)", aspect="equal")
fig.colorbar(scatter, ax=axes[0], label="Vm (mV)")

axes[1].plot(time_ms, vm[:, node], color="tab:blue", linewidth=1.8)
axes[1].scatter([time_ms[0]], [vm[0, node]], color="black", zorder=3,
                label=f"frame zero ({vm[0, node]:.3f} mV)")
axes[1].set(title=f"Default node {node} Vm trace",
            xlabel="Time (ms)", ylabel="Vm (mV)")
axes[1].grid(alpha=0.25)
axes[1].legend()
fig.suptitle("openCARP DrouhardRoberge cell-to-tissue study (10 × 10 mm)")
output = ROOT / "figures.png"
fig.savefig(output, dpi=180)
print(f"wrote {output}")
print(f"frame-zero map: {vm.shape[1]} nodes, Vm={vm[0, node]:.9f} mV at node {node}")
print(f"trace: {vm.shape[0]} frames, {time_ms[0]:g}–{time_ms[-1]:g} ms ({output_interval_ms:g} ms output interval)")
