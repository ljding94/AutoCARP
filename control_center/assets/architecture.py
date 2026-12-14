"""Render the AutoCARP architecture at a 180 mm manuscript width.

Requires matplotlib. Run this file to regenerate PDF, editable SVG, and
600 dpi PNG outputs beside the source.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, PathPatch
from matplotlib.path import Path as DrawingPath


ASSET_DIR = Path(__file__).resolve().parent


def extract_preview(run_dir):
    """Save a compact, provenance-linked view of a verified pinned run."""
    from autocarp.analysis import analyze_run, read_igb_frame

    run_dir = run_dir.resolve()
    result = analyze_run(run_dir)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    if result["verification_status"] != "passed":
        raise ValueError("The simulation preview requires a verified run")
    variant = manifest["variants"]["default"]
    vm_path = run_dir / variant["artifacts"]["vm"]
    points_path = run_dir / "default/meshes/tissue/block.pts"
    points = np.loadtxt(points_path, skiprows=1)[:, :2] / 1000
    header, _, _ = read_igb_frame(vm_path)
    frames = np.asarray([read_igb_frame(vm_path, index)[1]
                         for index in range(header["t"])])
    # The pinned tissue run stores one Vm frame per millisecond, including t=0.
    raw_header = vm_path.read_bytes()[:1024].decode("ascii")
    fields = dict(re.findall(r"([A-Za-z_][\w]*):([^\s]+)", raw_header))
    if (header["t"] != 51 or float(fields["inc_t"]) != 1
            or header["time_units"] != "ms" or header["units"] != "mV"
            or frames.shape[1] != len(points)):
        raise ValueError("Expected pinned 0–50 ms, 1 ms tissue Vm output with matching nodes")
    center = np.argmin(np.sum((points - (5, 5)) ** 2, axis=1))
    np.savez_compressed(
        ASSET_DIR / "simulation-preview.npz",
        points_mm=points, vm_map=frames[10], time_ms=np.arange(51),
        vm_trace=frames[:, center], probe_mm=points[center],
    )
    metadata = {
        "recipe": "cell-to-tissue", "variant": "default",
        "run_id": result["run_id"], "map_time_ms": 10,
        "probe_mm": points[center].tolist(), "trace_time_ms": [0, 50],
        "model": manifest["recipe"]["model"],
        "tutorial_revision": manifest["recipe"]["revision"],
        "opencarp_release": manifest["software"]["openCARP"]["release"],
        "opencarp_commit": manifest["software"]["openCARP"]["git_hash"],
        "carputils_commit": manifest["software"]["carputils"]["commit"],
        "resolved_inputs": {key: value for key, value in manifest["inputs"].items()
                            if key != "fingerprints"},
        "units": {"space": "mm", "time": "ms", "voltage": "mV"},
        "manifest_sha256": hashlib.sha256((run_dir / "manifest.json").read_bytes()).hexdigest(),
        "vm_sha256": hashlib.sha256(vm_path.read_bytes()).hexdigest(),
        "points_sha256": hashlib.sha256(points_path.read_bytes()).hexdigest(),
        "run_directory": str(run_dir),
        "reference": "docs/reference/cell-to-tissue.md",
        "preview_scope": "Illustrative spatial snapshot and local Vm trace. The recipe verifies the initialization handoff.",
    }
    (ASSET_DIR / "simulation-preview.json").write_text(json.dumps(metadata, indent=2) + "\n")


def draw_architecture():
    plt.rcParams.update({
        "font.family": ["Arial", "Helvetica", "DejaVu Sans"],
        "font.size": 8,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "savefig.facecolor": "white",
    })
    figure = plt.figure(figsize=(180 / 25.4, 158 / 25.4))
    axes = figure.add_axes((0, 0, 1, 1))
    axes.set(xlim=(0, 180), ylim=(-42, 116))
    axes.set_axis_off()

    ink = "#20343f"
    muted = "#4b606c"
    line = "#69808b"

    def label(x, y, text, size=8, weight="normal", color=ink, align="center"):
        return axes.text(x, y, text, fontsize=size, fontweight=weight,
                         color=color, ha=align, va="center", linespacing=1.6)

    def box(x, y, width, height, fill, border, linewidth=0.8):
        axes.add_patch(FancyBboxPatch(
            (x, y), width, height,
            boxstyle="round,pad=0,rounding_size=1.7",
            facecolor=fill, edgecolor=border, linewidth=linewidth,
        ))

    def arrow(start, end, both=False, dashed=False):
        patch = FancyArrowPatch(
            start, end, arrowstyle="<->" if both else "-|>",
            mutation_scale=8, linewidth=0.85,
            linestyle=(0, (3, 2.5)) if dashed else "-",
            color=line, shrinkA=0, shrinkB=0,
        )
        axes.add_patch(patch)

    def stroke(points, color, width=1.0):
        x, y = zip(*points)
        axes.plot(x, y, color=color, linewidth=width,
                  solid_capstyle="round", solid_joinstyle="round")

    def person(x, y, color):
        axes.add_patch(Circle((x, y + 1.5), 1.1, fill=False,
                              edgecolor=color, linewidth=1))
        stroke([(x - 2, y - 2), (x - 2, y - 0.8),
                (x - 1, y), (x + 1, y), (x + 2, y - 0.8),
                (x + 2, y - 2)], color)

    def chip(x, y, color):
        box(x - 2, y - 2, 4, 4, "none", color, 1)
        for delta in (-1, 1):
            stroke([(x - 3, y + delta), (x - 2, y + delta)], color)
            stroke([(x + 2, y + delta), (x + 3, y + delta)], color)
            stroke([(x + delta, y + 2), (x + delta, y + 3)], color)
            stroke([(x + delta, y - 2), (x + delta, y - 3)], color)
        stroke([(x - 1, y - 1), (x - 1, y + 1), (x + 1, y - 1),
                (x + 1, y + 1)], color, 0.8)

    def book(x, y, color):
        stroke([(x, y - 2), (x - 2.8, y - 1.5), (x - 2.8, y + 2),
                (x, y + 1.5), (x + 2.8, y + 2), (x + 2.8, y - 1.5),
                (x, y - 2), (x, y + 1.5)], color)

    def terminal(x, y, color):
        box(x - 3, y - 2.2, 6, 4.4, "none", color, 1)
        stroke([(x - 1.8, y + 0.9), (x - 0.7, y), (x - 1.8, y - 0.9)], color)
        stroke([(x + 0.3, y - 0.9), (x + 1.8, y - 0.9)], color)

    def gear(x, y, color):
        angles = np.arange(32) * np.pi / 16
        radii = np.tile([2.2, 2.2, 2.9, 2.9], 8)
        points = np.column_stack((x + radii * np.cos(angles),
                                  y + radii * np.sin(angles)))
        stroke([*points, points[0]], color, 0.9)
        axes.add_patch(Circle((x, y), 0.9, fill=False, edgecolor=color, linewidth=0.9))

    box(7, 96, 43, 14, "#ffffff", "#b7c3c9")
    person(14, 104.5, ink)
    label(32, 104.5, "Researcher", 8.5, "bold")
    label(28.5, 99.7, "Study request · review", 7, color=muted)

    box(66, 96, 107, 14, "#203e4a", "#203e4a")
    chip(75, 104, "#ffffff")
    label(119.5, 104.5, "Coding agent", 9, "bold", "#ffffff")
    label(119.5, 99.7, "Pi + Ergo · Codex · Claude Code · OpenCode", 7,
          color="#ffffff")
    arrow((50, 103), (66, 103), both=True)

    box(5, 31, 170, 53, "#f7f9fa", "#cbd5db")
    label(11, 78.7, "AutoCARP", 10, "bold", align="left")

    heart_points = [
        (106, 76), (100, 79.5), (104, 83), (106, 80.2),
        (108, 83), (112, 79.5), (106, 76),
    ]
    heart = DrawingPath(heart_points, [DrawingPath.MOVETO] + [DrawingPath.CURVE4] * 6)
    axes.add_patch(PathPatch(heart, facecolor="#edf5f3", edgecolor="#267d74", linewidth=0.8))
    label(114, 78.7, "Cardiac electrophysiology", 8, color=muted, align="left")

    cards = [
        (10, "Workflow skills", "Instructions and references\nWorkflow helpers",
         "#edf5f3", "#267d74"),
        (66, "Agent interfaces", "MCP server\nCLI entry point",
         "#edf3fa", "#356fa3"),
        (122, "Shared runtime", "Plan · run · analyze\nVerify · replay",
         "#faf3e8", "#9b6c25"),
    ]
    for (x, title, detail, fill, accent), icon in zip(cards, (book, terminal, gear)):
        box(x, 41, 48, 31, fill, "#c6d1d6")
        axes.plot((x + 4, x + 44), (61, 61), color=accent,
                  linewidth=1.5, solid_capstyle="round")
        icon(x + 6, 66, accent)
        label(x + 12, 66, title, 8.4, "bold", align="left")
        label(x + 24, 51.5, detail, 7.5, color=muted)

    # Skill guidance flows back to the agent along the gap between cards.
    guidance_points = [(58, 67), (62, 67), (62, 89), (80, 89), (80, 96)]
    guidance_path = DrawingPath(guidance_points,
                         [DrawingPath.MOVETO] + [DrawingPath.LINETO] * 4)
    axes.add_patch(PathPatch(guidance_path, facecolor="none",
                            edgecolor=line, linewidth=0.85,
                            linestyle=(0, (3, 2.5))))
    arrow((80, 93), (80, 96), dashed=True)
    arrow((94, 96), (94, 72))
    arrow((114, 56.5), (122, 56.5))

    box(75, 10, 44, 14, "#ffffff", "#b7c3c9")
    logo = plt.imread(ASSET_DIR / "opencarp-logo.png")
    axes.imshow(logo, extent=(76, 87.3, 11, 22), aspect="auto", zorder=3)
    label(90, 19, "openCARP", 8, "bold", align="left")
    label(90, 14, "+ carputils", 7, color=muted, align="left")

    box(129, 10, 44, 14, "#ffffff", "#b7c3c9")
    stroke([(132, 15), (132, 21), (135, 21), (137, 19),
            (137, 15), (132, 15)], muted)
    stroke([(135, 21), (135, 19), (137, 19)], muted, 0.7)
    stroke([(133, 16.2), (134, 17), (135, 16.5), (136, 18)], "#356fa3", 0.8)
    label(154, 18.5, "Study artifacts", 8, "bold")
    label(151, 13.8, "Outputs · provenance", 7, color=muted)
    arrow((136, 41), (107, 24), both=True)
    arrow((156, 41), (151, 24))

    arrow((8, 4), (16, 4))
    label(19, 4, "Execution / results", 7, color=muted, align="left")
    arrow((61, 4), (69, 4), dashed=True)
    label(72, 4, "Skill guidance", 7, color=muted, align="left")

    label(7, -4, "Example output · 2D cardiac tissue", 8.5, "bold", align="left")
    preview = np.load(ASSET_DIR / "simulation-preview.npz")
    map_axes = figure.add_axes((10 / 180, 8 / 158, 55 / 180, 25 / 158))
    points = preview["points_mm"]
    image = map_axes.tripcolor(points[:, 0], points[:, 1], preview["vm_map"],
                               shading="gouraud", cmap="cividis", vmin=-90, vmax=40, rasterized=True)
    map_axes.plot(*preview["probe_mm"], marker="o", markersize=3,
                  markerfacecolor="white", markeredgecolor="#20343f", markeredgewidth=0.6)
    map_axes.set(xlim=(0, 10), ylim=(0, 10), aspect="equal", xlabel="x (mm)", ylabel="y (mm)")
    map_axes.set_title("Membrane voltage at 10 ms", fontsize=7.5, pad=4)
    map_axes.tick_params(labelsize=7, length=2, pad=2)
    map_axes.set_xticks([0, 5, 10])
    map_axes.set_yticks([0, 5, 10])
    colorbar = figure.colorbar(image, ax=map_axes, fraction=0.06, pad=0.08, ticks=[-90, 0, 40])
    colorbar.ax.tick_params(labelsize=7, length=2)
    colorbar.set_label("Vm (mV)", fontsize=7, labelpad=3)

    trace_axes = figure.add_axes((91 / 180, 8 / 158, 78 / 180, 25 / 158))
    trace_axes.plot(preview["time_ms"], preview["vm_trace"], color="#267d74", linewidth=1.25)
    trace_axes.set(xlim=(0, 50), ylim=(-100, 50), xlabel="Time (ms)", ylabel="Vm (mV)")
    trace_axes.set_title("Voltage at the marked tissue node", fontsize=7.5, pad=4)
    trace_axes.tick_params(labelsize=7, length=2, pad=2)
    for plot in (map_axes, trace_axes):
        plot.xaxis.label.set_size(7)
        plot.yaxis.label.set_size(7)
        plot.spines["top"].set_visible(False)
        plot.spines["right"].set_visible(False)
        for spine in plot.spines.values():
            spine.set_linewidth(0.6)

    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    bounds = figure.bbox
    for text in axes.texts:
        extent = text.get_window_extent(renderer)
        if not bounds.contains(extent.x0, extent.y0) or not bounds.contains(extent.x1, extent.y1):
            raise ValueError(f"Text outside figure: {text.get_text()}")
    return figure


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, help="Extract sample data from a verified pinned run")
    args = parser.parse_args()
    if args.run_dir:
        extract_preview(args.run_dir)
    output = ASSET_DIR
    figure = draw_architecture()
    for suffix in ("pdf", "svg", "png"):
        destination = output / f"architecture.{suffix}"
        figure.savefig(destination, dpi=600)
        if suffix == "svg":
            destination.write_text(
                "\n".join(line.rstrip() for line in destination.read_text().splitlines()) + "\n"
            )
        print(destination)
    plt.close(figure)
