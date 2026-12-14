"""Render the AutoCARP architecture at a 180 mm manuscript width.

Requires matplotlib. Run this file to regenerate PDF, editable SVG, and
600 dpi PNG outputs beside the source.
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, PathPatch
from matplotlib.path import Path as DrawingPath


def draw_architecture():
    plt.rcParams.update({
        "font.family": ["Arial", "Helvetica", "DejaVu Sans"],
        "font.size": 8,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "savefig.facecolor": "white",
    })
    figure = plt.figure(figsize=(180 / 25.4, 116 / 25.4))
    axes = figure.add_axes((0, 0, 1, 1))
    axes.set(xlim=(0, 180), ylim=(0, 116))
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

    box(7, 96, 43, 14, "#ffffff", "#b7c3c9")
    label(28.5, 104.5, "Researcher", 9, "bold")
    label(28.5, 99.7, "Study request · review", 7, color=muted)

    box(66, 96, 107, 14, "#203e4a", "#203e4a")
    label(119.5, 104.5, "Coding agent", 9, "bold", "#ffffff")
    label(119.5, 99.7, "Pi + Ergo · Codex · Claude Code · OpenCode", 7,
          color="#ffffff")
    arrow((50, 103), (66, 103), both=True)

    box(5, 31, 170, 53, "#f7f9fa", "#cbd5db")
    label(11, 78.7, "AutoCARP", 10, "bold", align="left")

    cards = [
        (10, "Workflow skills", "Instructions and references\nWorkflow helpers",
         "#edf5f3", "#267d74"),
        (66, "Agent interfaces", "MCP server\nCLI entry point",
         "#edf3fa", "#356fa3"),
        (122, "Shared runtime", "Plan · run · analyze\nVerify · replay",
         "#faf3e8", "#9b6c25"),
    ]
    for x, title, detail, fill, accent in cards:
        box(x, 41, 48, 31, fill, "#c6d1d6")
        axes.plot((x + 4, x + 44), (61, 61), color=accent,
                  linewidth=1.5, solid_capstyle="round")
        label(x + 24, 66, title, 9, "bold")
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
    label(97, 18.5, "openCARP + carputils", 8, "bold")
    label(97, 13.8, "Simulation engine", 7, color=muted)

    box(129, 10, 44, 14, "#ffffff", "#b7c3c9")
    label(151, 18.5, "Study artifacts", 8, "bold")
    label(151, 13.8, "Outputs · provenance", 7, color=muted)
    arrow((136, 41), (107, 24), both=True)
    arrow((156, 41), (151, 24))

    arrow((8, 4), (16, 4))
    label(19, 4, "Execution / results", 7, color=muted, align="left")
    arrow((61, 4), (69, 4), dashed=True)
    label(72, 4, "Skill guidance", 7, color=muted, align="left")

    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    bounds = figure.bbox
    for text in axes.texts:
        extent = text.get_window_extent(renderer)
        if not bounds.contains(extent.x0, extent.y0) or not bounds.contains(extent.x1, extent.y1):
            raise ValueError(f"Text outside figure: {text.get_text()}")
    return figure


if __name__ == "__main__":
    output = Path(__file__).resolve().parent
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
