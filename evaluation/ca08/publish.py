"""Publish compact, redistributable CA-08 evidence to a control-center stage."""

from html import escape
import json
from pathlib import Path
import shutil
import statistics

from evaluation.ca08.report import LABELS, case_reason


def publish(root, destination):
    root, destination = Path(root), Path(destination)
    for name in ('summary.json', 'protocol.json', 'report.pdf', 'comparison.png'):
        if not (root / name).is_file():
            raise FileNotFoundError(f'Build the complete report before publishing: {name}')
    summary = json.loads((root / 'summary.json').read_text())
    review_data = (json.loads((root / 'review-notes.json').read_text())
                   if (root / 'review-notes.json').is_file() else {})
    destination.mkdir(parents=True, exist_ok=True)
    for name in ('report.pdf', 'comparison.png', 'comparison.pdf', 'simulation.png',
                 'simulation.pdf', 'simulation.gif', 'simulation-provenance.json', 'protocol.json',
                 'review-notes.json', 'environment-audit.json'):
        source = root / name
        if source.is_file():
            shutil.copy2(source, destination / name)
        else:
            (destination / name).unlink(missing_ok=True)
    shutil.copy2(root / 'summary.json', destination / 'results.json')
    rows, cards, phase_rows = [], [], []
    for arm, label in LABELS.items():
        cases = [case for case in summary['cases'] if case['arm'] == arm]
        rows.append(f"<tr><th>{label}</th><td>{sum(c['status'] == 'passed' for c in cases)}/{len(cases)}</td>"
                    f"<td>{statistics.median(c['duration_s'] for c in cases):.1f} s</td>"
                    f"<td>{statistics.median(c['tool_calls'] for c in cases):.0f}</td></tr>")
        checks = [case.get('checks', {}) for case in cases]
        phases = (
            ('original_scientific_checks', 'replay_scientific_checks'),
            ('separate_replay_artifacts', 'reproduced_output_hashes'),
            ('original_preserved',),
            ('analysis_document', 'plot_source', 'agent_figure', 'replay_instructions'),
        )
        cells = ''.join(f"<td>{sum(all(c.get(k, False) for k in keys) for c in checks)}/{len(cases)}</td>" for keys in phases)
        phase_rows.append(f'<tr><th>{label}</th>{cells}</tr>')
    for case in summary['cases']:
        key = f"trial-{case['trial']}-{case['arm']}"
        case_dir = destination / 'attempts' / key
        case_dir.mkdir(parents=True, exist_ok=True)
        source = root / case['case_path']
        shutil.copy2(source / 'verification.json', case_dir / 'verification.json')
        workspace = source / 'workspace'
        links = [('verification.json', 'Independent checks')]
        for name in ('analysis.md', 'plot.py', 'figures.png', 'submission.json', 'original.json'):
            if (workspace / name).is_file():
                shutil.copy2(workspace / name, case_dir / name)
                links.append((name, name))
            else:
                (case_dir / name).unlink(missing_ok=True)
        for name in ('original-hashes-before.json', 'original-hashes-after.json'):
            if (source / name).is_file():
                shutil.copy2(source / name, case_dir / name)
                links.append((name, name))
            else:
                (case_dir / name).unlink(missing_ok=True)
        link_html = ' · '.join(f'<a href="{name}">{label}</a>' for name, label in links)
        analysis = (workspace / 'analysis.md').read_text() if (workspace / 'analysis.md').is_file() else 'No analysis.md delivered.'
        image = '<img src="figures.png" alt="Figure created by the evaluated agent">' if (case_dir / 'figures.png').is_file() else '<p>No agent figure delivered.</p>'
        reason = case_reason(root, case)
        observations = review_data.get('attempts', {}).get(case['case_path'], [])
        observation_html = ('<h2>Post-run review</h2><ul>' + ''.join(
            f'<li>{escape(note)}</li>' for note in observations
        ) + '</ul>') if observations else ''
        (case_dir / 'index.html').write_text(f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{key} · AutoCARP evaluation</title>
<style>body{{font:16px/1.6 system-ui;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#20343f}}img{{max-width:100%;height:auto}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f2f5f3;padding:1rem}}a{{color:#185d73}}</style>
<a href="../../index.html">Evaluation overview</a><h1>Trial {case['trial']} · {LABELS[case['arm']]}</h1>
<p><strong>{escape(case['status'])}</strong> · {case['duration_s']:.1f} seconds · {case['tool_calls']} tool calls</p>
<p>{escape(reason)}</p><p>{link_html}</p>
{observation_html}
<h2>Agent-authored figure</h2>{image}<p>Artifact presence is scored automatically. Interpretation requires review.</p>
<h2>Agent-authored analysis</h2><pre>{escape(analysis)}</pre></html>''')
        cards.append(f'<li><a href="attempts/{key}/index.html">Trial {case["trial"]} · {LABELS[case["arm"]]}</a> · {case["status"]}</li>')
    control_rows = []
    for control in summary.get('guardrails', []):
        name = control['case']
        source = root / 'controls/pi' / f'{name}-1'
        target = destination / 'controls' / name
        target.mkdir(parents=True, exist_ok=True)
        if (source / 'verification.json').is_file():
            shutil.copy2(source / 'verification.json', target / 'verification.json')
            control_link = '<p><a href="verification.json">Independent checks</a></p>'
        else:
            (target / 'verification.json').unlink(missing_ok=True)
            control_link = '<p>No verification record was produced.</p>'
        transcript = source / 'transcript-summary.json'
        answer = json.loads(transcript.read_text()).get('final_message', '') if transcript.is_file() else control.get('error', 'No final answer recorded.')
        (target / 'index.html').write_text(f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(name)} · AutoCARP control</title><style>body{{font:16px/1.6 system-ui;max-width:1000px;margin:2rem auto;padding:0 1rem}}pre{{white-space:pre-wrap;overflow-wrap:anywhere}}</style>
<a href="../../index.html">Evaluation overview</a><h1>{escape(name)} · {escape(control['status'])}</h1>
{control_link}<h2>Agent's final answer</h2><pre>{escape(answer)}</pre></html>''')
        control_rows.append(f'<li><a href="controls/{name}/index.html">{escape(name)}</a> · {escape(control["status"])}</li>')
    controls = ''.join(control_rows)
    review = ''
    if (root / 'review-notes.json').is_file():
        notes = review_data['notes']
        review = '<section><h2>What the review found</h2>' + ''.join(f'<p>{escape(note)}</p>' for note in notes) + '</section>'
    animation = ''
    if (destination / 'simulation.gif').exists():
        provenance = json.loads((destination / 'simulation-provenance.json').read_text())
        values = provenance['measurements']
        measurement_rows = ''.join(
            f'<tr><th>{variant}</th><td>{values[variant+".Vm"]["value"]:.6f}</td>'
            f'<td>{values[variant+".Cai"]["value"]:.6f}</td></tr>'
            for variant in ('default', 'sv_init')
        )
        animation = f'''<section><h2>Watch the tissue simulation</h2><p>A stimulus launches an electrical wave across a 10 × 10 mm tissue sheet. Colors show membrane voltage. Playback covers 50 ms and is slowed down. This is a tissue demonstration.</p>
<img src="simulation.gif" alt="Actual voltage propagation, default and saved-state initialization">
<p>The saved-cell state changes the tissue's starting voltage and calcium. Matching frame-zero values and the simulator log verify that the handoff worked.</p>
<div class="table-scroll"><table><thead><tr><th>Initialization</th><th>Vm at 0 ms (mV)</th><th>Cai at 0 ms (µM)</th></tr></thead><tbody>{measurement_rows}</tbody></table></div>
<img src="simulation.png" alt="Voltage maps at 10 ms and local voltage traces">
<p><a href="simulation-provenance.json">Source files, hashes, units, and pinned versions</a></p></section>'''
    (destination / 'index.html').write_text(f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>CA-08 · AutoCARP effectiveness</title>
<link rel="icon" href="data:,"><link rel="stylesheet" href="../../styles.css?v=3">
<script src="../../dashboard.js?v=3" defer></script>
<style>.evaluation-media img{{display:block;max-width:100%;height:auto;border-radius:12px}}table{{border-collapse:collapse;width:100%;margin:1rem 0}}th,td{{padding:.7rem;text-align:left;border-bottom:1px solid #cbd6d1}}.table-scroll{{overflow-x:auto;max-width:100%}}.table-scroll table{{min-width:680px;overflow-wrap:normal;word-break:normal}}.table-scroll th:first-child{{white-space:nowrap}}a{{color:#185d73}}code{{overflow-wrap:anywhere}}</style></head>
<body><main class="frame stage-page" data-stage="CA-08"><nav><a href="../../index.html">Control center</a></nav>
<p class="notice" id="notice" role="status">Loading stage…</p><article id="stage" hidden class="evaluation-media">
<section><h2>Does AutoCARP help the agent?</h2><p>Three paired trials compare Pi with local Ergo on the same pinned cell-to-tissue task. Both arms receive the same simulator, reference, general tools, and {summary['protocol']['timeout_s']}-second budget. Scored attempts receive zero human interventions.</p>
<p><a href="report.pdf">Download the final report.pdf</a> · <a href="results.json">All measured outcomes</a> · <a href="protocol.json">Fixed protocol</a></p>
<div class="table-scroll"><table><thead><tr><th>Agent</th><th>Complete task passes</th><th>Median elapsed time</th><th>Median tool calls</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<img src="comparison.png" alt="Completion, elapsed time, and tool-call comparison"><p>Dots show individual attempts. Times include the full session. The baseline receives the upstream tutorial and calcium-output instructions.</p>
<p>A complete pass requires both initialization variants, correct Vm/Cai, saved-state load evidence, separate matching replay files, preserved original outputs, and agent-authored analysis and figure artifacts.</p></section>
<section><h2>Which parts worked?</h2><div class="table-scroll"><table><thead><tr><th>Agent</th><th>Scientific handoff</th><th>Matching replay</th><th>Preservation evidence</th><th>Analysis artifacts</th></tr></thead><tbody>{''.join(phase_rows)}</tbody></table></div><p>A missing valid pre-replay marker leaves preservation unverified. It does not establish that files changed. Analysis artifact checks cover delivery; scientific interpretation is reviewed separately.</p></section>
{review}{animation}<section><h2>Inspect every attempt</h2><p>Each page shows the evaluated agent's figure and analysis alongside independent numerical checks. Both successful and failed attempts are retained.</p><ul>{''.join(cards)}</ul>
<p>Raw transcripts and full simulator outputs remain locally under <code>{escape(str(root.relative_to(root.parents[1])) if root.parent.name == 'runs' else root.name)}</code>. Open its index.html for the complete audit trail.</p></section>
<section><h2>Failure-handling controls</h2><ul>{controls}</ul><p>These AutoCARP-only checks are excluded from the paired rates. Each page includes the agent's answer and independent checks. Full transcripts remain with the local raw evidence.</p></section>
<section><h2>What remains unproven</h2><p>This small sample covers one recipe, model, host, machine, and pre-provisioned simulator. Fresh-machine installation, additional recipes, and whole-heart workflows require separate evaluation. PNG presence and numerical checks do not establish the quality of every scientific interpretation.</p>
<p>The evaluated agents wrote their own analyses and figures. The evaluator generated this comparison, the animation, the independent simulation plots, and the PDF.</p></section>
</article></main></body></html>''')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence_root', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    publish(args.evidence_root, args.destination)
