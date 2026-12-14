"""Generate readable HTML, figures, and a PDF from recorded CA-08 outcomes."""

from __future__ import annotations

from html import escape
import json
from pathlib import Path
import statistics

from evaluation.ca06 import host_acceptance as shared

COLORS = {"baseline": "#8c99a0", "autocarp": "#267d74"}
LABELS = {"baseline": "Pi alone", "autocarp": "Pi + AutoCARP"}


def case_reason(root, case):
    failed = [key for key, passed in case.get("checks", {}).items() if not passed]
    if "original_preserved" in failed:
        before = Path(root) / case["case_path"] / "original-hashes-before.json"
        failed[failed.index("original_preserved")] = (
            "Original preservation unverified: no valid pre-replay marker"
            if not before.exists() else "Original file hashes changed"
        )
    if case.get("error"):
        failed.insert(0, case["error"])
    if not case.get("completed", True):
        failed.insert(0, "Session exceeded time budget" if case.get("exit_code") == 124
                      else f"Agent did not finish (exit {case.get('exit_code')})")
    return ", ".join(failed) or "All required checks passed"


def build_figures(root, cases):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10,
                         "pdf.fonttype": 42, "svg.fonttype": "none"})
    figure, axes = plt.subplots(1, 3, figsize=(11, 3.2), layout="constrained")
    arms = ("baseline", "autocarp")
    groups = [[case for case in cases if case["arm"] == arm] for arm in arms]
    values = [
        [sum(case["status"] == "passed" for case in group) for group in groups],
        [statistics.median(case["duration_s"] for case in group) for group in groups],
        [statistics.median(case["tool_calls"] for case in group) for group in groups],
    ]
    for index, (axis, metric, title) in enumerate(zip(
        axes, values, ("Complete task passes", "Median elapsed seconds", "Median tool calls")
    )):
        axis.bar([LABELS[arm] for arm in arms], metric,
                 color=[COLORS[arm] for arm in arms], width=0.6)
        axis.set_title(title)
        axis.spines[["top", "right"]].set_visible(False)
        upper = max(max(metric), 1)
        if index:
            key = "duration_s" if index == 1 else "tool_calls"
            upper = max(upper, max(case[key] for case in cases))
        else:
            upper = max(len(group) for group in groups)
            axis.set_yticks(range(upper + 1))
        axis.set_ylim(0, upper * 1.25)
        for x, value in enumerate(metric):
            if index:
                key = "duration_s" if index == 1 else "tool_calls"
                points = [case[key] for case in groups[x]]
                offsets = np.linspace(-0.10, 0.10, len(points))
                axis.scatter(x + offsets, points, color="#163e48", s=18, zorder=3)
            axis.text(x, value + max(max(metric), 1) * 0.04,
                      f"{value:.0f}" if index else f"{int(value)}/{len(groups[x])}",
                      ha="center")
    figure.savefig(root / "comparison.png", dpi=180)
    figure.savefig(root / "comparison.pdf")
    plt.close(figure)

    candidate = next((case for case in cases
                      if case["arm"] == "autocarp" and case.get("original", {}).get("passed")), None)
    if candidate is None:
        return None
    workspace = root / candidate["case_path"] / "workspace"
    submission = candidate["submission"]
    figure, axes = plt.subplots(2, 2, figsize=(10, 6.2), layout="constrained")
    fields_by_variant = {}
    times_by_variant = {}
    sources = {}
    for row, variant in enumerate(("default", "sv_init")):
        source = workspace / submission["original"][variant]["vm"]
        raw = source.read_bytes()
        import re
        fields = dict(re.findall(r"([A-Za-z_][\w]*):([^\s]+)", raw[:1024].decode("ascii")))
        nodes = int(fields["x"]) * int(fields["y"]) * int(fields["z"])
        dtype = ">f4" if fields.get("systeme") == "big_endian" else "<f4"
        frames = np.frombuffer(raw, dtype=dtype, offset=1024).reshape(int(fields["t"]), nodes)
        times = float(fields.get("org_t", 0)) + np.arange(frames.shape[0]) * float(fields["inc_t"])
        times_by_variant[variant] = times
        fields_by_variant[variant] = frames
        sources[variant] = {"path": submission["original"][variant]["vm"],
                            "sha256": shared.sha256_file(source), "igb_header": fields}
        # The pinned tutorial writes the 51 x 51 sheet in x-fast order.
        axis = axes[row, 0]
        map_index = int(np.argmin(abs(times - 10)))
        mesh = axis.imshow(frames[map_index].reshape(51, 51), extent=(0, 10, 0, 10),
                           origin="lower", cmap="cividis", vmin=-90, vmax=40)
        axis.set(xlabel="x (mm)", ylabel="y (mm)", title=f"{variant}: Vm at {times[map_index]:g} ms")
        axis.plot(5, 5, "wo", markersize=4)
        figure.colorbar(mesh, ax=axis, label="Vm (mV)", shrink=0.85)
        axes[row, 1].plot(times, frames[:, 1300],
                          color=COLORS["autocarp"])
        axes[row, 1].set(xlabel="Time (ms)", ylabel="Vm (mV)",
                         title=f"{variant}: node at (5, 5) mm", xlim=(times[0], times[-1]))
        axes[row, 1].spines[["top", "right"]].set_visible(False)
    figure.savefig(root / "simulation.png", dpi=180)
    figure.savefig(root / "simulation.pdf")
    plt.close(figure)
    from matplotlib.animation import FuncAnimation, PillowWriter
    figure, axes = plt.subplots(1, 2, figsize=(7, 3.6), layout="constrained")
    images = []
    if not np.array_equal(times_by_variant['default'], times_by_variant['sv_init']):
        raise ValueError('Animation requires matching IGB frame times')
    times = times_by_variant['default']
    for axis, variant in zip(axes, ("default", "sv_init")):
        images.append(axis.imshow(fields_by_variant[variant][0].reshape(51, 51),
                                  extent=(0, 10, 0, 10), origin="lower",
                                  cmap="cividis", vmin=-90, vmax=40))
        axis.set(xlabel="x (mm)", ylabel="y (mm)", title=variant)
    figure.colorbar(images[0], ax=list(axes), label="Vm (mV)", shrink=0.75)
    title = figure.suptitle("Tissue voltage · 0 ms")

    def update(frame):
        for mesh, variant in zip(images, ("default", "sv_init")):
            mesh.set_data(fields_by_variant[variant][frame].reshape(51, 51))
        title.set_text(f"Tissue voltage · {times[frame]:g} ms")
        return [*images, title]

    animation = FuncAnimation(figure, update, frames=len(times), interval=100)
    animation.save(root / "simulation.gif", writer=PillowWriter(fps=10), dpi=110)
    plt.close(figure)
    shared.write_json(root / "simulation-provenance.json", {
        "source_attempt": candidate["case_path"], "sources": sources,
        "pins": shared.PINNED, "map_frame_ms": 10,
        "trace_node": 1300, "trace_coordinate_mm": [5, 5],
        "shape": [51, 51], "coordinate_units": "mm", "voltage_units": "mV",
        "time_ms": times.tolist(),
        "animation": "All 51 output frames at 10 frames/s; playback is slowed down",
        "measurements": candidate["original"]["measurements"],
    })
    return candidate


def build_report(root):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak,
    )
    root = Path(root)
    summary = shared.load_json(root / "summary.json")
    cases = summary["cases"]
    protocol = summary["protocol"]
    sample = build_figures(root, cases)
    rates = {
        arm: {"passed": sum(c["status"] == "passed" for c in cases if c["arm"] == arm),
              "total": sum(c["arm"] == arm for c in cases)}
        for arm in LABELS
    }
    summary["rates"] = rates
    shared.write_json(root / "summary.json", summary)

    styles = getSampleStyleSheet()
    styles["BodyText"].fontSize = 10
    styles["BodyText"].leading = 14
    story = []

    def paragraph(text, style="BodyText"):
        story.append(Paragraph(escape(text), styles[style]))
        story.append(Spacer(1, 3 * mm))

    def table(rows, widths=None):
        wrapped = [[Paragraph(escape(str(cell)), styles["BodyText"]) for cell in row]
                   for row in rows]
        item = Table(wrapped, colWidths=widths, repeatRows=1, hAlign="LEFT")
        item.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7efeb")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd6d1")),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(item)
        story.append(Spacer(1, 4 * mm))

    paragraph("AutoCARP effectiveness evaluation", "Title")
    paragraph(f"Pi {protocol['host_version']} with local Ergo", "Heading2")
    sentence = " · ".join(
        f"{LABELS[arm]}: {value['passed']}/{value['total']} complete task passes"
        for arm, value in rates.items()
    )
    paragraph(sentence, "Heading2")
    paragraph(
        "A complete pass requires real default and saved-state simulations, "
        "correct reported measurements, verified state loading, separate matching "
        "replay outputs, preserved original files, and agent-authored analysis and figure artifacts."
    )
    story.append(Image(str(root / "comparison.png"), width=174 * mm, height=51 * mm))
    paragraph("What this measures", "Heading2")
    paragraph(protocol["scope"])
    paragraph(
        "Both arms use the same prompt, reference material, preinstalled simulator, "
        "model configuration, and general-purpose read/write/edit/bash tools. "
        "AutoCARP adds its researcher skill, MCP server, and CLI. Trial order alternates. "
        "Manual interventions during scored attempts are zero. Failed attempts remain in the results."
    )
    for limitation in protocol["limitations"]:
        paragraph(limitation)
    story.append(PageBreak())

    paragraph("Attempt outcomes", "Title")
    rows = [["Trial / arm", "Outcome", "Seconds", "Tools", "Failed checks"]]
    for case in cases:
        reason = case_reason(root, case)
        rows.append([f"{case['trial']} / {LABELS[case['arm']]}", case["status"],
                     f"{case['duration_s']:.1f}", case["tool_calls"], reason])
    table(rows, [35 * mm, 22 * mm, 18 * mm, 15 * mm, 84 * mm])
    paragraph(
        "Elapsed time includes the full agent session. Tool calls count recorded "
        "tool_execution_start events. Token usage is retained in summary.json, "
        "including cached input when reported. Chart dots show individual attempts. These small-sample results support "
        "a workflow-specific observation and do not estimate general agent performance."
    )
    if summary.get("guardrails"):
        paragraph("Failure-handling controls", "Heading2")
        table([["Control", "Outcome"]] + [
            [case["case"], case["status"]] for case in summary["guardrails"]
        ], [120 * mm, 54 * mm])
        paragraph("These AutoCARP-only controls exercise missing setup, an incomplete run, and an unsupported model. They are excluded from the paired task-completion rates.")
    paragraph("Build and protocol", "Heading2")
    paragraph(f"AutoCARP source commit: {protocol['source_commit']}")
    paragraph(f"Installed wheel SHA-256: {protocol['wheel_sha256']}")
    paragraph(f"{protocol['trials']} paired trials with a {protocol['timeout_s']}-second budget per attempt. "
              f"{protocol['order']}. {protocol['installation']}.")
    story.append(PageBreak())

    paragraph("Simulation evidence", "Title")
    if sample:
        paragraph(
            "These evaluator-generated plots read the scientifically passing AutoCARP attempt's "
            "raw voltage files. The map and trace illustrate propagation. Scientific "
            "acceptance checks apply to initialization values and the saved-state handoff."
        )
        story.append(Image(str(root / "simulation.png"), width=174 * mm, height=108 * mm))
        rows = [["Initialization", "Vm at 0 ms (mV)", "Cai at 0 ms (uM)"]]
        values = sample["original"]["measurements"]
        for variant in ("default", "sv_init"):
            rows.append([variant, f"{values[variant+'.Vm']['value']:.6f}",
                         f"{values[variant+'.Cai']['value']:.6f}"])
        table(rows, [58 * mm] * 3)
        paragraph(f"Source attempt: {sample['case_path']}")
        paragraph(
            f"openCARP {shared.PINNED['opencarp_git_hash']}; "
            f"carputils {shared.PINNED['carputils_commit']}; "
            f"tutorial {shared.PINNED['example_revision']}"
        )
    else:
        paragraph("No AutoCARP attempt produced scientifically passing original outputs.")
    story.append(PageBreak())

    findings = root / "review-notes.json"
    if findings.exists():
        paragraph("Interpretation and remaining gaps", "Title")
        paragraph("Post-run manager inspection. These observations do not change the fixed acceptance scores.")
        for note in shared.load_json(findings)["notes"]:
            paragraph(note)
        story.append(PageBreak())

    paragraph("How to audit the result", "Title")
    paragraph(
        "The agent authors submission.json, analysis.md, plot.py, and figures.png. "
        "The evaluator authors verification.json, the comparison charts, the scientific "
        "preview above, this PDF, and the HTML evidence index."
    )
    for name, description in (
        ("protocol.json", "Task, budgets, ordering, tested build, and evaluation limitations."),
        ("summary.json", "Every attempt and the numerical checks supporting its outcome."),
        ("trial-N/ARM/events.jsonl", "Raw Pi conversation and tool trace."),
        ("trial-N/ARM/transcript-summary.json", "Parsed final agent answer."),
        ("trial-N/ARM/verification.json", "Independent acceptance checks and artifact fingerprints."),
        ("trial-N/ARM/original-hashes-before.json", "Artifacts captured after original.json was published."),
        ("trial-N/ARM/original-hashes-after.json", "Original fingerprints after the session ended."),
        ("trial-N/ARM/workspace/", "Agent-authored analysis, figures, scripts, and simulation files."),
    ):
        paragraph(f"{name} — {description}")
    paragraph(
        "Reference tolerances are 0.001 mV for initial Vm and 0.0001 uM for initial Cai. "
        "The independent reader checks every frame-zero node, units, state file, "
        "parameter reference, simulator load log, and original/replay output equality. "
        "The presence of an agent PNG is an artifact check, and does not validate the "
        "scientific content of that PNG."
    )
    document = SimpleDocTemplate(str(root / "report.pdf"), pagesize=A4,
                                 rightMargin=18 * mm, leftMargin=18 * mm,
                                 topMargin=16 * mm, bottomMargin=16 * mm,
                                 title="AutoCARP effectiveness evaluation",
                                 author="AutoCARP evaluation")

    def page_number(canvas, document):
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(192 * mm, 10 * mm, f"AutoCARP evaluation · {document.page}")

    document.build(story, onFirstPage=page_number, onLaterPages=page_number)

    cards = []
    for case in cases:
        path = case["case_path"]
        links = [
            (f"{path}/verification.json", "Independent checks"),
            (f"{path}/transcript-summary.json", "Agent answer and trace"),
            (f"{path}/events.jsonl", "Raw events"),
        ]
        workspace = root / path / "workspace"
        for name in ("analysis.md", "plot.py", "figures.png", "submission.json"):
            if (workspace / name).is_file():
                links.append((f"{path}/workspace/{name}", name))
        link_html = " · ".join(f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'
                               for url, label in links)
        reason = case_reason(root, case)
        cards.append(
            f'<details data-arm="{case["arm"]}"><summary>Trial {case["trial"]} · '
            f'{LABELS[case["arm"]]} · <strong>{case["status"]}</strong> · '
            f'{case["duration_s"]:.1f} s · {case["tool_calls"]} tool calls</summary>'
            f'<p>{escape(reason)}</p><p>{link_html}</p></details>'
        )
    guardrail_html = ""
    if summary.get("guardrails"):
        guardrail_html = "<h2>Failure-handling controls</h2>" + "".join(
            f'<p>{escape(case["case"])}: <strong>{escape(case["status"])}</strong> · '
            f'<a href="controls/pi/{escape(case["case"])}-1/verification.json">Checks</a></p>'
            for case in summary["guardrails"]
        )
    limitations = "".join(f"<li>{escape(item)}</li>" for item in protocol["limitations"])
    simulation = '<h2>Actual simulation outputs</h2><img src="simulation.gif" alt="Default and saved-state tissue voltage propagation over 50 milliseconds"><p>Playback is slowed down. Both maps use the same voltage scale. <a href="simulation-provenance.json">Source hashes and numerical provenance</a></p><img src="simulation.png" alt="Default and saved-state tissue voltage maps and local traces">' if sample else ""
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AutoCARP evaluation · Pi + Ergo</title>
<style>
body{{font:16px/1.55 system-ui;color:#20343f;background:#f5f7f4;margin:0}}
main{{max-width:1100px;margin:auto;padding:2rem 1.25rem}}h1{{line-height:1.1}}
img{{display:block;width:100%;height:auto;background:white;border-radius:12px}}
a{{color:#185d73}}details{{padding:1rem;background:white;border:1px solid #d6dfdb;border-radius:8px;margin:.8rem 0;overflow-wrap:anywhere}}
summary{{cursor:pointer}}select{{font:inherit;padding:.5rem}}.note{{max-width:80ch}}
</style><main><h1>Does AutoCARP help Pi run a cardiac simulation?</h1>
<p>{escape(sentence)}</p><p><a href="report.pdf">Download report.pdf</a> ·
<a href="summary.json">All outcomes</a> · <a href="protocol.json">Evaluation protocol</a></p>
<img src="comparison.png" alt="Task completion, elapsed time, and tool-call comparison">
<p class="note">Same local Ergo model, simulator, task, reference, and time budget. Three requirements are scored independently: scientific outputs, reproducible replay, and analysis artifacts. All attempts are retained.</p>
<label for="arm">Show attempts </label><select id="arm"><option value="all">All</option><option value="baseline">Pi alone</option><option value="autocarp">Pi + AutoCARP</option></select>
{''.join(cards)}{guardrail_html}{simulation}
<h2>Interpretation and limits</h2><ul>{limitations}</ul>
<p>Agent figures are preserved with each attempt. The scientific preview and this report are generated independently by the evaluator.</p>
</main><script>document.getElementById("arm").addEventListener("change",function(){{
document.querySelectorAll("[data-arm]").forEach(node=>node.hidden=this.value!=="all"&&node.dataset.arm!==this.value)
}})</script></html>"""
    (root / "index.html").write_text(html)
    print(f"Report: {root / 'index.html'}", flush=True)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence_root", type=Path)
    build_report(parser.parse_args().evidence_root)
