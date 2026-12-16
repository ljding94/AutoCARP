"""Publish compact agent-authored study reports, keeping the independent verdict separate."""
import argparse
import hashlib
from html import escape
import json
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit


def publish(roots, output, revisions=None):
    revisions=revisions or {}
    out=Path(output);out.mkdir(parents=True,exist_ok=True);records=[]
    for root in map(Path,roots):
        summary=json.loads((root/'summary.json').read_text())
        for result in summary['cases']:
            source=root/result['case_path'];ws=source/'workspace';tid=result['study_id']
            name=tid if not any(c['study_id']==tid for c in records) else tid+'-attempt-'+str(1+sum(c['study_id']==tid for c in records))
            dest=out/'studies'/name
            if dest.exists():raise ValueError('Published study directory exists; preserve existing evidence or use a fresh output')
            dest.mkdir(parents=True)
            revision=None;preferred_ws=ws
            if tid in revisions:
                revision_root=Path(revisions[tid]);revision=json.loads((revision_root/'summary.json').read_text())
                if not revision['passed']:raise ValueError('Report revision did not pass its acceptance checks')
                independent=json.loads((revision_root/'independent-review.json').read_text())
                if not independent['passed']:raise ValueError('Independent report revision checks failed')
                revision['independent_review']=independent
                shutil.copyfile(revision_root/'independent-review.json',dest/'report-revision-raw-checks.json')
                preferred_ws=revision_root/revision['case_path']/'workspace'
                if (ws/'report').is_dir():shutil.copytree(ws/'report',dest/'report-original')
                shutil.copyfile(revision_root/revision['case_path']/'verification.json',dest/'report-revision-verification.json')
                shutil.copyfile(revision_root/'protocol.json',dest/'report-revision-protocol.json')
                shutil.copyfile(ws/'report-spec.json',dest/'report-spec-original.json')
            if (preferred_ws/'report').is_dir():shutil.copytree(preferred_ws/'report',dest/'report')
            for filename in ('plan.json','report-spec.json','snapshot.json'):
                if (ws/filename).is_file():shutil.copyfile(ws/filename,dest/filename)
            for filename in ('verification.json','answer-and-trace.json','termination.json','tool-calls.json'):
                if (source/filename).is_file():shutil.copyfile(source/filename,dest/filename)
            for filename in ('protocol.json','input-integrity.json'):
                if (root/filename).is_file():shutil.copyfile(root/filename,dest/filename)
            if preferred_ws!=ws:shutil.copyfile(preferred_ws/'report-spec.json',dest/'report-spec.json')
            # Never publish event streams or raw simulator logs. Declared report
            # assets have already been restricted to images/PDF/CSV/JSON by core.
            for p in dest.rglob('*'):
                if p.is_file() and p.suffix in ('.json','.html','.csv'):
                    for url in re.findall(r'https?://[^\s<>"\x27]+',p.read_text(errors='replace')):
                        if urlsplit(url).username is not None:
                            raise ValueError('Credential-bearing URL found in a proposed public artifact')
            report_spec=json.loads((preferred_ws/'report-spec.json').read_text()) if (preferred_ws/'report-spec.json').exists() else {}
            prov=json.loads((preferred_ws/'report/provenance.json').read_text()) if (preferred_ws/'report/provenance.json').exists() else {}
            visuals=[a for a in prov.get('artifacts',[]) if a['role'] in ('figure','animation')]
            preview=next((a['copied_path'] for a in visuals if a['role']=='animation'),visuals[0]['copied_path'] if visuals else None)
            records.append({**result,'published_path':'studies/'+name,'title':report_spec.get('title',tid.title()),'agent_summary':report_spec.get('summary','No completed agent report'),'preview':preview,'source_run':str(root),'visual_count':len(visuals),'report_revision':revision,'published_report':{'path':'studies/'+name+'/report/report.pdf','sha256':hashlib.sha256((dest/'report/report.pdf').read_bytes()).hexdigest() if (dest/'report/report.pdf').exists() else None,'independent_check_record':'studies/'+name+('/report-revision-raw-checks.json' if revision else '/verification.json')}})
    sections=[]
    for r in records:
        base=r['published_path'];has_report=(out/base/'report/report.html').is_file()
        status='Independent checks passed' if r['passed'] else 'Checks need attention'
        image=f'<a href="{base}/report/report.html"><img src="{base}/report/{escape(r["preview"],quote=True)}" alt="Recorded {escape(r["study_id"])} study outputs"></a>' if r['preview'] else ''
        links=f'<a class="button" href="{base}/report/report.html">Inspect agent report</a> · <a href="{base}/report/report.pdf">Agent PDF</a>' if has_report else 'No completed report'
        if r.get('report_revision'):
            links+=f'<br><small>Figure/report corrected after review; no simulation rerun. <a href="{base}/report-revision-verification.json">Revision checks</a> · <a href="{base}/report-original/report.pdf">Original PDF preserved</a></small>'
        friendly={'cell':'Cell pacing and captured restitution','tissue':'Calibration and 3D tissue propagation','organ':'Paced-cell state to prepared ventricles'}[r['study_id']]
        measured=r['independent_measurements']
        if r['study_id']=='cell': highlight=f"{measured['pacing']['complete_beats']} complete beats · {measured['restitution']['captured_s2_beats']} captured S2 response"
        elif r['study_id']=='tissue': highlight=f"{measured['calibration']['speed_m_per_s']:g} m/s · {measured['slab']['nodes']:,} slab nodes · {measured['slab']['frames']} frames"
        else: highlight=f"{measured['activation']['activated_nodes']:,} activated nodes · {measured['state_transfer']['time_end_ms']:g} ms window"
        checks=''.join(f'<li>{"Pass" if v else "Fail"}: {escape(k.replace("_"," "))}</li>' for k,v in r['checks'].items())
        sections.append(f'<section class="study" id="{escape(r["study_id"])}"><p class="eyebrow">{escape(r["study_id"].upper())} · {r["duration_s"]:.1f} s · {r["tool_calls"]} tools</p><h3>{escape(friendly)}</h3><p class="status">{status}</p>{image}<p class="highlight">{escape(highlight)}</p><p>{links}</p><details><summary>Agent interpretation</summary><p>{escape(r["agent_summary"])}</p></details><p><a href="{base}/verification.json">Independent raw checks</a> · <a href="{base}/report-spec.json">Agent-written specification</a> · <a href="{base}/protocol.json">Protocol and runtime</a></p><details><summary>All acceptance checks</summary><ul>{checks}</ul></details></section>')
    body=''.join(sections)
    (out/'results.json').write_text(json.dumps({'scope':'development_nonbenchmark','cases':records},indent=2,allow_nan=False)+'\n')
    (out/'index.html').write_text('''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>CA-14 · Agent-led cardiac studies</title><link rel="icon" href="data:,"><link rel="stylesheet" href="../../styles.css?v=3"><script src="../../dashboard.js?v=3" defer></script><style>.stage-page{max-width:1240px}.study-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr));gap:1rem}.study{border:1px solid #c8d8d1;border-radius:14px;background:#fff;padding:1.2rem;min-width:0;overflow-wrap:anywhere}.study img{width:100%;height:240px;object-fit:contain;background:#f7faf8;border-radius:8px}.study h3{line-height:1.25}.study p{font-size:.9rem}.eyebrow{color:#116d64;font-size:.75rem!important;font-weight:700;letter-spacing:.05em}.status{font-weight:700;color:#146a56}.button{font-weight:700}.study ul{padding-left:1rem}.study a{color:#145f71;text-underline-offset:3px}.study details summary{display:flex;justify-content:space-between;gap:1rem;padding:.6rem 0;min-height:0}.study .highlight{font-weight:700;color:#2a5960}.study details p{font-size:.85rem}.lead{font-size:1.1rem;max-width:75ch}</style></head><body><main class="frame stage-page" data-stage="CA-14"><nav><a href="../../index.html">Control center</a> · <a href="../ca-12/index.html">Frozen native-agent comparison</a></nav><p class="notice" id="notice" role="status">Loading stage…</p><article id="stage" hidden><h2>From scientific request to an agent-written report</h2><p class="lead">Pi with local Ergo used the installed AutoCARP plugin on Spark to execute, measure, visualize and replay these studies. The agent wrote each report's scientific narrative and source-linked claims. AutoCARP assembled the portable HTML/PDF; an independent checker recomputed the raw results.</p><p><strong>Development demonstrations.</strong> These studies are separate from CA-12 efficacy rates. Click a figure or <strong>Inspect agent report</strong> for the intermediate visuals, analysis and source index. The agent's document and the independent verdict are linked separately.</p><div class="study-grid">'''+body+'''</div><h2>How the studies were checked</h2><p>Exact protocols, original bench/IGB files, complete beats, captured restitution, field clocks, plotted CSV data, source hashes, state transfer and a fresh replay were checked separately from the agent's document. Every recorded attempt is retained. Human review records are in <a href="review.json">review.json</a>; full raw outputs/events remain under the recorded Spark run directories.</p><p><a href="results.json">All results and checks</a> · <a href="reference-provenance.json">Pinned reference provenance</a> · <a href="reference-expected.json">Independent reference values</a> · <a href="scientific-attribution.json">Prepared mesh attribution and limitations</a></p><p>The cell protocol yielded one captured restitution point. The calibrated cable and 3D slab are separate experiments. The short prepared-heart demonstration uses isotropic conductivities and placeholder fibers; it does not establish physiological validation or complete ventricular activation.</p></article></main></body></html>''')
    return records


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='append',required=True);p.add_argument('--output',required=True);p.add_argument('--revision',action='append',default=[],help='study_id=/absolute/revision-root')
    a=p.parse_args();publish(a.run,a.output,dict(value.split('=',1) for value in a.revision))
