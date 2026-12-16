"""Readable reports for the native-agent comparison; unsuccessful attempts remain visible."""
from html import escape
from pathlib import Path
import json
import statistics

LABELS={'native':'Native agent','skills':'Skills only','cli':'Skills + CLI','autocarp':'AutoCARP'}


def build_report(root):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Image,PageBreak,Table,TableStyle
    from reportlab.lib import colors
    root=Path(root);summary=json.loads((root/'summary.json').read_text());protocol=summary['protocol'];cases=summary['cases']
    inspector_head=''
    if (root/'visualizations/manifest.js').is_file():
        from evaluation.visuals.publish import HEAD
        inspector_head=HEAD
    hosts=list(protocol['hosts']);arms=protocol['arms'];tasks=protocol['tasks']
    host_label='host' if len(hosts)==1 else 'hosts'
    planned=len(hosts)*len(arms)*len(tasks)*protocol['trials']
    status=json.loads((root/'run-status.json').read_text()) if (root/'run-status.json').exists() else {}
    if len(cases)!=planned or status.get('state')=='interrupted':
        raise ValueError('Refusing a comparative report for an incomplete or interrupted cohort')
    stats=[]
    for host in hosts:
        for arm in arms:
            group=[c for c in cases if c['host']==host and c['arm']==arm]
            stats.append({'host':host,'arm':arm,'passed':sum(c['passed'] for c in group),'total':len(group),
                          'median_seconds_all_attempts':statistics.median(c['duration_s'] for c in group),
                          'median_tools_all_attempts':statistics.median(c['tool_calls'] for c in group),
                          'timeouts':sum(c['exit_code']==124 for c in group),
                          'measurements_accepted':sum(c['checks'].get('reported_measurements',False) for c in group),
                          'sessions_completed':sum(c['checks'].get('agent_finished',False) for c in group)})
    pairs=[]
    for host in hosts:
        for task in tasks:
            for trial in range(1,protocol['trials']+1):
                pair={c['arm']:c for c in cases if c['host']==host and c['task_id']==task['id'] and c['trial']==trial}
                if 'native' in pair and 'autocarp' in pair:
                    pairs.append({'host':host,'task':task['id'],'trial':trial,
                        'native_pass':pair['native']['passed'],'autocarp_pass':pair['autocarp']['passed'],
                        'time_ratio':pair['autocarp']['duration_s']/pair['native']['duration_s']})
    summary['statistics']={'groups':stats,'pairs':pairs,'both_passed_pairs':sum(p['native_pass'] and p['autocarp_pass'] for p in pairs),
                           'autocarp_only_passes':sum(p['autocarp_pass'] and not p['native_pass'] for p in pairs),
                           'native_only_passes':sum(p['native_pass'] and not p['autocarp_pass'] for p in pairs)}
    summary['statistics']['by_scale']=[{'host':h,'arm':a,'scale':s,
        'passed':sum(c['passed'] for c in cases if c['host']==h and c['arm']==a and c['scale']==s),
        'total':sum(1 for c in cases if c['host']==h and c['arm']==a and c['scale']==s)}
        for h in hosts for a in arms for s in dict.fromkeys(t['scale'] for t in tasks)]
    contrasts=[]
    for host in hosts:
        groups={s['arm']:s for s in stats if s['host']==host}
        if {'native','autocarp'}<=groups.keys():
            n,a=groups['native'],groups['autocarp']
            delta=100*(a['passed']/a['total']-n['passed']/n['total'])
            contrasts.append(f"{host}: AutoCARP {a['passed']}/{a['total']} versus native {n['passed']}/{n['total']} complete passes ({delta:+.1f} percentage points on this recorded task set).")
    summary['statistics']['descriptive_contrasts']=contrasts
    (root/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'pdf.fonttype':42})
    fig,axes=plt.subplots(1,2,figsize=(10,3.5),layout='constrained')
    labels=[f"{s['host']}\n{LABELS[s['arm']]}" for s in stats]
    palette=['#8c99a0' if s['arm']=='native' else '#267d74' for s in stats]
    rates=[s['passed']/s['total'] for s in stats]
    axes[0].bar(labels,rates,color=palette);axes[0].set_ylim(0,1.2);axes[0].set_title('Complete task acceptance')
    for i,s in enumerate(stats):axes[0].text(i,rates[i]+.03,f"{s['passed']}/{s['total']}",ha='center')
    medians=[s['median_seconds_all_attempts'] for s in stats]
    axes[1].bar(labels,medians,color=palette);axes[1].set_title('Median seconds, all attempts')
    axes[1].set_ylim(0,max(medians)*1.3)
    for i,v in enumerate(medians):axes[1].text(i,v+max(medians)*.04,f'{v:.1f}',ha='center')
    for ax in axes:ax.spines[['top','right']].set_visible(False)
    fig.savefig(root/'comparison.png',dpi=180);fig.savefig(root/'comparison.pdf');plt.close(fig)
    matrix=np.array([[np.mean([c['passed'] for c in cases if c['task_id']==task['id'] and c['host']==host and c['arm']==arm]) for host in hosts for arm in arms] for task in tasks])
    fig,ax=plt.subplots(figsize=(9,7.5),layout='constrained');ax.imshow(matrix,vmin=0,vmax=1,cmap='YlGnBu',aspect='auto')
    ax.set_yticks(range(len(tasks)),[f"{t['scale']} · {t['title']}" for t in tasks],fontsize=9)
    ax.set_xticks(range(len(hosts)*len(arms)),[f'{h}\n{LABELS[a]}' for h in hosts for a in arms],fontsize=9)
    for row in range(len(tasks)):
        for col in range(matrix.shape[1]):ax.text(col,row,f'{matrix[row,col]:.0%}',ha='center',va='center',color='white' if matrix[row,col]>.6 else '#15353a')
    ax.set_title(f"Acceptance by task · {protocol['trials']} fresh attempts per cell")
    fig.savefig(root/'coverage.png',dpi=180);fig.savefig(root/'coverage.pdf');plt.close(fig)
    styles=getSampleStyleSheet();styles['BodyText'].fontSize=10;styles['BodyText'].leading=14;story=[]
    def para(text,style='BodyText'):story.append(Paragraph(escape(text),styles[style]));story.append(Spacer(1,3*mm))
    prefix='UNSCORED PREFLIGHT · ' if protocol.get('preflight') else ''
    para(prefix+'AutoCARP versus native agents','Title')
    para(f"{len(tasks)} tasks · {len(hosts)} {host_label} · {protocol['trials']} repetitions · local Ergo",'Heading2')
    for contrast in contrasts:para(contrast)
    para('Same host/model and general tools within each pair, identical scientific inputs and reference material, pre-provisioned simulator, fresh profiles, alternating order, and zero manual assistance during scored attempts.')
    story.append(Image(str(root/'comparison.png'),width=174*mm,height=61*mm))
    for s in stats:para(f"{s['host']} / {LABELS[s['arm']]}: {s['passed']}/{s['total']} passes, median {s['median_seconds_all_attempts']:.1f} seconds and {s['median_tools_all_attempts']:.0f} tool calls (all attempts); {s['timeouts']} timeouts.")
    para('A lower elapsed time alone is insufficient evidence of a better scientific workflow. Acceptance includes requested numerical answers and task-specific raw output, replay, or plotted-data checks. Failed attempts and timeouts remain in every denominator.')
    para(f"Paired outcomes: {summary['statistics']['autocarp_only_passes']} AutoCARP-only passes; {summary['statistics']['native_only_passes']} native-only passes; {summary['statistics']['both_passed_pairs']} pairs where both passed.")
    story.append(PageBreak());para('Coverage and task outcomes','Title');story.append(Image(str(root/'coverage.png'),width=174*mm,height=145*mm))
    para('Cells show acceptance on the recorded task set. Each scale and host remains visible. This task selection is not a random sample of every cardiac modeling problem.')
    controls=json.loads((root/'controls-summary.json').read_text()) if (root/'controls-summary.json').exists() else {'cases':[]}
    control_html=''
    if controls['cases']:
        story.append(PageBreak());para('Separate scope and error controls','Title')
        para('AutoCARP-only checks of missing prerequisites, incomplete outputs and unsupported model requests. These are excluded from all native-agent performance denominators.')
        rows=[]
        for c in controls['cases']:
            reason=', '.join(k for k,v in c['checks'].items() if not v) or 'All fixed checks passed'
            para(f"{c['host']} / {c['title']}: {'passed' if c['passed'] else 'failed'}; {reason}.")
            base=c['case_path']
            rows.append(f'<li data-case-path="{escape(base,quote=True)}">{escape(c["host"])} · {escape(c["title"])} · {"passed" if c["passed"] else "failed"} · <a href="{base}/verification.json">Checks</a> · <a href="{base}/answer-and-trace.json">Agent answer</a></li>')
        control_html='<h2>Separate scope and error controls</h2><p>AutoCARP-only controls, excluded from native-agent rates. <a href="controls/protocol.json">Control protocol</a></p><ul>'+''.join(rows)+'</ul>'
    for name in ('cell.png','restitution.png','cable.png','slab.png','organ.png'):
        if (root/name).exists():
            story.append(PageBreak());para('Reference simulation · '+name.removesuffix('.png'),'Title');story.append(Image(str(root/name),width=174*mm,height=110*mm))
            para('Evaluator-generated figure from actual reference simulations, separate from agent performance. See scientific-provenance.json and plotted-samples.npz for sources, hashes, and plotted data. Agent-authored figures and checks remain attached to their attempts.')
    story.append(PageBreak());para('Methods, limits, and audit','Title')
    para(f"Tested source {protocol['source_commit']}. Wheel SHA-256 {protocol['wheel_sha256']}.")
    for limitation in protocol['limitations']:para(limitation)
    para('protocol.json fixes tasks, expected reference values, inputs, budgets, versions, and ordering before the first scored attempt. summary.json retains every outcome. Each attempt has verification.json, raw events, its final answer, and the full workspace. PNG presence does not establish scientific interpretation quality. Use plotted CSV checks and inspect the preserved figure and methods.')
    para('Scientific references are pinned to the recorded openCARP, carputils, and experiment versions. Organ anatomy is from Zenodo record 4419783 under CC BY 4.0. Organ results demonstrate bounded execution and state handoff on coarse isotropic anatomy; physiological validation is outside this benchmark.')
    para('This compares the complete AutoCARP bundle with native tools. Component ablations were not run. Repeated tasks on one local model and machine provide descriptive evidence, not a population-wide efficacy estimate. Timing includes failures and timeouts at the fixed budget.')
    if (root/'review-notes.json').exists():
        review=json.loads((root/'review-notes.json').read_text())
        story.append(PageBreak());para('Post-run review','Title')
        for note in review.get('notes',[]):para(note)
    def page(canvas,doc):canvas.setFont('Helvetica',8);canvas.drawRightString(192*mm,10*mm,f'AutoCARP native-agent benchmark · {doc.page}')
    SimpleDocTemplate(str(root/'report.pdf'),pagesize=A4,leftMargin=18*mm,rightMargin=18*mm,topMargin=16*mm,bottomMargin=16*mm,title=prefix+'AutoCARP native-agent benchmark',author='AutoCARP evaluation').build(story,onFirstPage=page,onLaterPages=page)
    rows=[]
    for c in cases:
        base=c['case_path'];failed=', '.join(k for k,v in c['checks'].items() if not v)
        links=f'<a href="{base}/verification.json">Checks</a> · <a href="{base}/answer-and-trace.json">Answer</a> · <a href="{base}/tool-calls.json">Tool calls</a>'
        if (root/base/'events.jsonl').exists():links+=f' · <a href="{base}/events.jsonl">Full local events</a>'
        elif (root/base/'raw-evidence.json').exists():links+=f' · <a href="{base}/raw-evidence.json">Raw artifact hashes</a>'
        for name in ('answer.json','figure.png','figure.csv'):
            relative=c.get('plot_artifacts',{}).get(name,name)
            if (root/base/'workspace'/relative).exists():links+=f' · <a href="{base}/workspace/{relative}">{name}</a>'
        rows.append(f'<details data-case-path="{escape(base,quote=True)}" data-host="{c["host"]}" data-scale="{c["scale"]}" data-pass="{str(c["passed"]).lower()}"><summary>{escape(c["host"])} · {escape(c["title"])} · {LABELS[c["arm"]]} · trial {c["trial"]} · {"passed" if c["passed"] else "failed"} · {c["duration_s"]:.1f}s</summary><p>{escape(c.get("error",failed) or "All fixed checks passed")}</p><p>{links}</p></details>')
    scientific=''.join(f'<h2>{n.removesuffix(".png").title()} reference simulation</h2><img src="{n}" alt="Recorded {n.removesuffix(".png")} reference simulation">' for n in ('cell.png','restitution.png','cable.png','slab.png','organ.png') if (root/n).exists())
    if scientific:scientific='<h2>Actual scientific coverage</h2><p>Evaluator-generated reference figures, separate from measured agent performance. <a href="scientific-provenance.json">Sources and attribution</a> · <a href="plotted-samples.npz">Plotted samples</a></p>'+scientific
    if (root/'organ.gif').exists():scientific+='<h2>Watch the ventricular run</h2><img src="organ.gif" alt="Recorded partial ventricular voltage propagation"><p>Spatial frames from 0–30 ms, slowed down to 4 frames per second.</p>'
    review_html=''
    if (root/'review-notes.json').exists():review_html='<h2>What the review found</h2>'+''.join(f'<p>{escape(n)}</p>' for n in json.loads((root/'review-notes.json').read_text()).get('notes',[]))
    group_rows=''.join(f'<tr><th>{escape(s["host"])} / {LABELS[s["arm"]]}</th><td>{s["passed"]}/{s["total"]}</td><td>{s["measurements_accepted"]}/{s["total"]}</td><td>{s["sessions_completed"]}/{s["total"]}</td><td>{s["timeouts"]}</td></tr>' for s in stats)
    (root/'index.html').write_text(f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{prefix}AutoCARP benchmark</title>{inspector_head}
<style>body{{font:16px/1.55 system-ui;background:#f5f7f4;color:#20343f;margin:0}}main{{max-width:1150px;padding:2rem 1rem;margin:auto}}img{{width:100%;height:auto}}details{{background:white;border:1px solid #cbd6d1;border-radius:8px;padding:.8rem;margin:.6rem 0;overflow-wrap:anywhere}}summary{{cursor:pointer}}a{{color:#185d73}}select{{font:inherit;padding:.4rem}}.table-scroll{{overflow-x:auto;max-width:100%}}table{{border-collapse:collapse;min-width:620px;width:100%}}th,td{{padding:.6rem;text-align:left;border-bottom:1px solid #cbd6d1}}</style><main>
<h1>{prefix}AutoCARP versus native agents</h1><p>{len(tasks)} tasks · {len(hosts)} {host_label} · {protocol['trials']} repetitions · local Ergo</p>
{''.join(f'<p>{escape(c)}</p>' for c in contrasts)}
<p><a href="report.pdf">Download report.pdf</a> · <a href="protocol.json">Frozen protocol</a> · <a href="summary.json">All outcomes</a></p>
<img src="comparison.png" alt="Measured task acceptance and elapsed times"><img src="coverage.png" alt="Acceptance for every task and host">
<p>All failed attempts remain visible. Same host, model, general tools, inputs, and budget within each pair. AutoCARP adds its scientific skills, MCP tools, and shared CLI runtime.</p>
<div class="table-scroll"><table><thead><tr><th>Host / arm</th><th>Complete pass</th><th>Measurements accepted</th><th>Session completed</th><th>Timeouts</th></tr></thead><tbody>{group_rows}</tbody></table></div>
<p>Complete acceptance also requires task-specific raw execution, replay, or plotted-data checks. Correct reported numbers alone do not pass execution tasks. Elapsed-time medians include every attempt, including failures.</p>{review_html}
<label>Host <select id="host"><option value="all">All</option>{''.join(f'<option>{h}</option>' for h in hosts)}</select></label>
<label>Outcome <select id="outcome"><option value="all">All</option><option value="false">Failed</option><option value="true">Passed</option></select></label>
{''.join(rows)}{control_html}{scientific}<h2>Limits</h2><ul>{''.join(f'<li>{escape(l)}</li>' for l in protocol['limitations'])}</ul></main>
<script>const hostFilter=document.getElementById('host'),outcomeFilter=document.getElementById('outcome');function filter(){{document.querySelectorAll('details[data-host][data-scale][data-pass]').forEach(e=>e.hidden=(hostFilter.value!=='all'&&e.dataset.host!==hostFilter.value)||(outcomeFilter.value!=='all'&&e.dataset.pass!==outcomeFilter.value))}}hostFilter.onchange=filter;outcomeFilter.onchange=filter;</script></html>''')
    from evaluation.visuals.publish import publish
    publish(root)
    print('Report:',root/'index.html',flush=True)


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('root');build_report(p.parse_args().root)
