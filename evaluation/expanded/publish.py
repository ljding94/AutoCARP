"""Compact, source-preserving publication; private logs are never copied."""
from pathlib import Path
import hashlib
import json
import re
import shutil
from urllib.parse import unquote
from html import unescape
from html.parser import HTMLParser
from evaluation.ca09.report import build_report
from evaluation.visuals.publish import publish as attach
from evaluation.expanded.run import sha


def has_url_credentials(text):
    # Inspect authority/userinfo without parsing host literals. Markdown and
    # model citations may contain bracketed host names that urlsplit rejects.
    values=[text,unescape(text)]
    try:
        pending=[json.loads(text)]
        while pending:
            value=pending.pop()
            if isinstance(value,str):values.append(value)
            elif isinstance(value,dict):pending.extend(value.values())
            elif isinstance(value,list):pending.extend(value)
    except (ValueError,TypeError):pass
    pattern=r'https?://[^/\s<>"\x27]*@'
    return any(re.search(pattern,decoded.replace('\\/','/'),re.I) is not None
               for value in values for decoded in (value,unquote(value)))


def copy_safe(source,target,diagnostic=False):
    source=Path(source);target=Path(target)
    if source.suffix in ('.html','.json','.csv','.txt','.js'):
        text=source.read_text(errors='replace')
        if has_url_credentials(text):
            if not diagnostic:
                raise ValueError('Credential-bearing URL in proposed artifact; private source preserved, publication blocked')
            # Unbound diagnostic text may contain sensitive shell arguments.
            # Publish an explicit stub; never alter source-bound scientific assets.
            record={'publication_redaction':'Diagnostic omitted because URL userinfo may contain credentials. Original retained privately on Spark.','source_sha256':sha(source),'source_bytes':source.stat().st_size,'private_source':str(source)}
            target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(record,indent=2)+'\n')
            return record
    target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)



def copy_report_images(workspace,destination):
    """Retain local image references used by agent-written report HTML."""
    workspace=Path(workspace).resolve();destination=Path(destination);records=[]
    class Images(HTMLParser):
        def __init__(self):super().__init__();self.sources=[]
        def handle_starttag(self,tag,attrs):
            if tag=='img':self.sources.extend(v for k,v in attrs if k=='src' and v)
    for html in (workspace/'report').rglob('*.html'):
        parser=Images();parser.feed(html.read_text(errors='replace'))
        for src in parser.sources:
            if re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:',src) or src.startswith('//'):continue
            original=(html.parent/unquote(src.split('?',1)[0].split('#',1)[0])).resolve()
            if not original.is_relative_to(workspace) or original.suffix.lower() not in ('.png','.gif'):continue
            target=destination/original.relative_to(workspace)
            if target.exists() or not original.is_file() or original.stat().st_size>20_000_000:continue
            copy_safe(original,target);records.append({'path':str(original.relative_to(workspace)),'sha256':sha(original)})
    return records


def publish(root,output,pilot=False):
    root=Path(root);out=Path(output);out.mkdir(parents=True,exist_ok=False)
    s=json.loads((root/'summary.json').read_text());p=s['protocol'];cases=s['cases'];redactions=[]
    if len(cases)!=p['planned_attempts']:raise ValueError('No comparative report for an incomplete cohort')
    if not json.loads((root/'input-integrity.json').read_text())['passed']:raise ValueError('Input integrity failed')
    for n in ('summary.json','protocol.json','input-integrity.json','input-fingerprints.json','run-status.json'):copy_safe(root/n,out/n)
    for c in cases:
        case=root/c['case_path'];dest=out/c['case_path'];ws=case/'workspace'
        for n in ('verification.json','answer-and-trace.json','tool-calls.json','timing.json','isolation-probes.json'):
            redacted=copy_safe(case/n,dest/n,diagnostic=n in ('tool-calls.json','answer-and-trace.json'))
            if redacted:redactions.append({'published_path':str((dest/n).relative_to(out)),**redacted})
        for n in ('answer.json','report-spec.json','snapshot.json','plan.json'):
            if (ws/n).is_file():copy_safe(ws/n,dest/'workspace'/n)
        for relative in c.get('plot_artifacts',{}).values():
            source=ws/relative
            if source.is_file() and source.stat().st_size<=20_000_000:copy_safe(source,dest/'workspace'/relative)
        # Only explicit report products, no original/replay raw trees or logs.
        if (ws/'report').is_dir():
            for f in (ws/'report').rglob('*'):
                if f.is_file() and not f.is_symlink() and f.suffix in ('.png','.pdf','.gif','.json','.csv','.html') and f.stat().st_size<=20_000_000:
                    copy_safe(f,dest/'workspace'/f.relative_to(ws))
        copy_report_images(ws,dest/'workspace')
        raw={str(f.relative_to(ws)):{'sha256':sha(f),'bytes':f.stat().st_size} for tree in ('original','replay') for f in (ws/tree).rglob('*') if f.is_file() and not f.is_symlink()}
        (dest/'raw-evidence.json').write_text(json.dumps({'source_case_on_spark':str(case),'host_logs':{n:{'sha256':sha(case/n),'bytes':(case/n).stat().st_size} for n in ('events.jsonl','stderr.log')},'simulation_artifacts':raw,'note':'Full raw outputs and logs stay private on Spark. This publication preserves exact copied artifact bytes.'},indent=2)+'\n')
    if (root/'visualizations').is_dir():
        for f in (root/'visualizations').rglob('*'):
            if f.is_file():copy_safe(f,out/f.relative_to(root))
    (out/'publication-redactions.json').write_text(json.dumps({'scope':'Unbound diagnostic text only; scientific assets and frozen grades unchanged','records':redactions},indent=2)+'\n')
    # Reuse established aggregate reports and interactive matched-pair inspector.
    build_report(out);attach(out)
    # Automated documents must identify their pending human review on the cover.
    from io import BytesIO
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
    from pypdf import PdfReader,PdfWriter
    cover=BytesIO();canvas_pdf=canvas.Canvas(cover,pagesize=A4)
    canvas_pdf.setFont('Helvetica-Bold',16);canvas_pdf.drawString(45,780,'PRELIMINARY - human review pending')
    canvas_pdf.setFont('Helvetica',11);canvas_pdf.drawString(45,748,'AutoCARP expanded native-agent comparison')
    canvas_pdf.drawString(45,725,'Unscored pilot; excluded from main efficacy rates.' if pilot else '108 frozen primary attempts. All failures retained.')
    canvas_pdf.drawString(45,690,'Scientific narrative, figures and PDF layout require post-run human review.')
    canvas_pdf.drawString(45,667,'One Pi/local Ergo configuration; variants and repetitions are correlated.')
    canvas_pdf.save();cover.seek(0)
    old_pdf=BytesIO((out/'report.pdf').read_bytes());writer=PdfWriter();writer.append(PdfReader(cover));writer.append(PdfReader(old_pdf))
    temporary=out/'report-preliminary.pdf'
    with temporary.open('wb') as stream:writer.write(stream)
    temporary.replace(out/'report.pdf')
    sums=[]
    for family in dict.fromkeys(c['family'] for c in cases):
        for arm in ('native','autocarp'):
            group=[c for c in cases if c['family']==family and c['arm']==arm];sums.append({'family':family,'arm':arm,'passed':sum(c['passed'] for c in group),'total':len(group),'plugin_adoption':sum(c['plugin_adoption'] for c in group)})
    (out/'family-summary.json').write_text(json.dumps({'descriptive_only':True,'groups':sums,'note':'Variants and repeats within six families are correlated. No population-wide inference is claimed.'},indent=2)+'\n')
    # Preserve the standalone report. Every run can open its own agent PDF and GIF.
    html=(out/'index.html').read_text();html=html.replace('<main>','<main><p><strong>PRELIMINARY — human scientific and visual review pending.</strong> '+('Unscored pilot; excluded from main rates.' if pilot else 'Frozen 108-attempt cohort; all failures retained.')+'</p><p><a href="family-summary.json">Family outcomes and tool adoption</a></p>',1)
    for c in cases:
        base=c['case_path'];links=[]
        if (out/base/'workspace/report/report.pdf').is_file():links.append(f'<a href="{base}/workspace/report/report.pdf">Agent PDF</a>')
        if (out/base/'workspace/report/report.html').is_file():links.append(f'<a href="{base}/workspace/report/report.html">Agent report</a>')
        manifest_path=out/'visualizations/manifest.js'
        if manifest_path.exists():
            manifest=json.loads(manifest_path.read_text().split('=',1)[1].rstrip(';\n'));entry=next((e for e in manifest['cases'] if e['id']==base),None)
            if entry and (out/'visualizations'/(entry['assetId']+'.gif')).exists():links.append(f'<a href="visualizations/{entry["assetId"]}.gif">Saved-frame GIF</a>')
        if links:
            marker=f'href="{base}/verification.json">Checks</a>';html=html.replace(marker,marker+' · '+' · '.join(links))
    (out/'index.html').write_text(html);(out/'benchmark.html').write_text(html)
    return {'cases':len(cases),'report_sha256':sha(out/'report.pdf'),'path':str(out),'human_review':'pending'}
