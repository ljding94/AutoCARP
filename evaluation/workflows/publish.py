"""Publish preserved CA-17 submissions without rerunning or regrading attempts."""
import argparse
import hashlib
import html
from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
from urllib.parse import urlsplit

from pypdf import PdfReader
from evaluation.expanded.publish import has_url_credentials


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class StaticHTML(HTMLParser):
    def handle_starttag(self,tag,attrs):
        if tag in ('script','iframe','object','embed'):raise ValueError('Active submitted HTML is not publishable')
        for key,value in attrs:
            if key.lower().startswith('on'):raise ValueError('Active submitted HTML attribute')
            if key in ('src','href') and value:
                u=urlsplit(value)
                if u.scheme or u.netloc:
                    if key=='src' or u.scheme not in ('https','http'):raise ValueError('Unexpected external/active HTML resource')
                elif u.path and not (self.root/u.path).resolve().is_relative_to(self.root):raise ValueError('HTML resource escapes report')


def check_file(path,root):
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):raise ValueError('Source asset escapes submission')
    if path.stat().st_size>20*1024*1024:raise ValueError('Submission asset exceeds 20 MiB')
    if path.suffix not in ('.json','.html','.csv','.pdf','.png','.gif'):raise ValueError('Unexpected submitted asset type')
    if path.suffix in ('.json','.html','.csv'):
        text=path.read_text(errors='strict')
        if has_url_credentials(text):raise ValueError('Bound source contains URL credentials; preserve privately')
        if path.suffix=='.html':
            parser=StaticHTML();parser.root=path.parent.resolve();parser.feed(text)
    elif path.suffix=='.pdf':
        if has_url_credentials('\n'.join(p.extract_text() or '' for p in PdfReader(path).pages)):raise ValueError('PDF contains URL credentials; preserve privately')


def publish(campaign,output,audit_file=None):
    campaign=Path(campaign).resolve();out=Path(output).absolute()
    if out.exists() or out.is_symlink() or out.resolve().is_relative_to(campaign):raise ValueError('Fresh publication must be outside campaign')
    status=json.loads((campaign/'status.json').read_text())
    if status['state']!='completed' or status['completed']!=4:raise ValueError('All four attempts must finish before publication')
    summary=json.loads((campaign/'summary.json').read_text());cases=summary['cases']
    if len(cases)!=4 or {(c['task'],c['version']) for c in cases}!={(k,v) for k in ('tissue','organ') for v in ('old','new')}:raise ValueError('Incomplete or duplicate schedule')
    before={str(campaign/'summary.json'):sha(campaign/'summary.json'),str(campaign/'protocol.json'):sha(campaign/'protocol.json')}
    audit_data=json.loads(Path(audit_file).read_text()) if audit_file else None
    if audit_data and (audit_data.get('summary_sha256')!=before[str(campaign/'summary.json')] or not audit_data.get('sources_unchanged') or not audit_data.get('posthoc')):raise ValueError('Audit does not bind the frozen campaign')
    if audit_file:before[str(Path(audit_file).resolve())]=sha(audit_file)
    prepared=[]
    # Inspect every bound source before creating a public folder.
    for case in cases:
        folder=campaign/case['task']/case['version'];ws=folder/'workspace';verification=folder/'verification.json'
        before[str(verification)]=sha(verification)
        options=list((ws/'report').glob('report.pdf'))+list((ws/'reports').rglob('report.pdf'))
        report=max(options,key=lambda p:p.stat().st_mtime_ns).parent if options else None
        files=[]
        if report:
            for p in sorted(report.rglob('*')):
                if p.is_file() or p.is_symlink():
                    check_file(p,report);before[str(p)]=sha(p);files.append(p)
            provenance=json.loads((report/'provenance.json').read_text())
            for a in provenance['artifacts']:
                asset=report/a['copied_path']
                if not asset.resolve().is_relative_to(report.resolve()) or sha(asset)!=a['sha256']:raise ValueError('Report source asset hash mismatch')
        prepared.append((case,verification,report,files))
    out.mkdir(parents=True)
    records=[]
    for case,verification,report,files in prepared:
        relative='cases/'+case['task']+'-'+case['version'];destination=out/relative;destination.mkdir(parents=True)
        shutil.copy2(verification,destination/'verification.json');movie=None
        if report:
            for p in files:
                target=destination/'report'/p.relative_to(report);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
            gifs=sorted((destination/'report').rglob('*.gif'))
            if gifs:movie=gifs[0].relative_to(out).as_posix()
        records.append({'task':case['task'],'version':case['version'],'passed':case['passed'],'duration_s':case['duration_s'],'tool_calls':case['tool_calls'],'checks':case['checks'],'details':case['details'],'movie':movie,'report':relative+'/report/report.html' if report else None,'pdf':relative+'/report/report.pdf' if report else None,'verification':relative+'/verification.json'})
    for name in ('summary.json','protocol.json','status.json'):shutil.copy2(campaign/name,out/name)
    if audit_file:shutil.copy2(audit_file,out/'evidence-audit.json')
    if audit_data:
        for c in records:
            match=next(a for a in audit_data['records'] if a['task']==c['task'] and a['version']==c['version'])
            if match['frozen_passed']!=c['passed']:raise ValueError('Audit changed the frozen verdict')
            c['posthoc_contract_satisfied']=match['audited_task_contract_satisfied']
            c['audit_peak_corroboration']=match.get('peak_narrative_corroboration')
    groups=[]
    for kind in ('tissue','organ'):
        cards=[]
        for version in ('old','new'):
            c=next(c for c in records if c['task']==kind and c['version']==version);failed=[k for k,v in c['checks'].items() if not v]
            movie=f'<img src="{c["movie"]}" alt="Submitted saved-frame {kind} movie for {version} plugin">' if c['movie'] else '<p>No saved-frame movie submitted in a portable report.</p>'
            links=f'<a href="{c["verification"]}">Independent checks</a>'
            if c['report']:links+=f' · <a href="{c["report"]}">Agent study</a> · <a href="{c["pdf"]}">PDF</a>'
            annotation=('<p><strong>Post-hoc contract audit: '+('satisfied' if c['posthoc_contract_satisfied'] else 'not satisfied')+'</strong></p>') if 'posthoc_contract_satisfied' in c else ''
            if c.get('audit_peak_corroboration',{}):
                annotation+='<p>Requested cell peak is '+('corroborated in the narrative and declared sources.' if c['audit_peak_corroboration']['corroborated'] else 'not corroborated in both narrative and declared sources.')+'</p>'
            cards.append(f'<article><p class="eyebrow">{version} plugin · Frozen automated check: {"PASS" if c["passed"] else "FAIL"}</p>{annotation}<h3>{c["duration_s"]:.1f} s · {c["tool_calls"]} tools</h3>{movie}<p>{html.escape("All checks passed." if not failed else "Failed: "+", ".join(failed))}</p><p>{links}</p></article>')
        groups.append('<section><h2>'+kind.title()+' workflow</h2><div class="grid">'+''.join(cards)+'</div></section>')
    page='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>CA-17 · Old/new development comparison</title><style>body{max-width:1180px;margin:2rem auto;padding:0 1rem;background:#f1f7f8;color:#12343c;font:16px/1.6 system-ui}a{color:#006e73}h1{line-height:1.15}.grid{display:grid;grid-template-columns:1fr 1fr;gap:1rem}article{padding:1.2rem;background:white;border:1px solid #d6e4e7;border-radius:12px;min-width:0;overflow-wrap:anywhere}img{width:100%;height:auto}.eyebrow{text-transform:uppercase;letter-spacing:.1em;font-size:.85rem;font-weight:700}section{margin:2rem 0}.note{padding:1rem;border-left:4px solid #c58d32;background:#fff9eb}@media(max-width:750px){.grid{grid-template-columns:1fr}}</style><a href="../index.html">← CA-17 demos and implementation</a><h1>Old/new plugin development comparison</h1><p class="note">Two workflows, one trial per version, one Pi/local Ergo configuration. Protocols were used during implementation. These are descriptive development results, not a held-out effectiveness estimate or a revision to CA-16.</p><p>Both versions received the same task and budget, and their own shipped skill suite. All attempts and failures are retained; there were no automatic retries. Movies are actual submissions. Missing evidence stays missing. Earlier PDF rendering limitations in old-version submissions are preserved; their HTML/JSON retain the original text.</p>'''+''.join(groups)+'''<p>Numerical reproducibility at a pinned configuration is separate from physiological validity and mesh/time convergence. Coarse isotropic ventricles and placeholder fibers remain limitations.</p><p><a href="protocol.json">Frozen protocol</a> · <a href="summary.json">All recorded outcomes</a> · <a href="publication.json">Publication integrity</a></p></html>'''
    if audit_data:
        old_organ=next(c for c in records if c['task']=='organ' and c['version']=='old')
        if old_organ.get('audit_peak_corroboration') and old_organ['audit_peak_corroboration']['corroborated'] and not old_organ['posthoc_contract_satisfied']:
            page=page.replace('<p>Both versions received', '<p class="note">The old organ report includes the correct cell peak in its narrative and declared measurements but omits a dedicated claim-index entry. The brief was ambiguous about requiring that additional binding; this is not a simulation failure.</p><p>Both versions received')
        page=page.replace('<h1>Old/new plugin development comparison</h1>', '<h1>Old/new plugin development comparison</h1><p class="note"><strong>Discovery errors in the frozen checker:</strong> the brief did not require a snapshot filename or a particular JSON key for achieved cable speed. A separate, read-only post-hoc audit tests the same snapshot chronology, full-tree hashes, exact claim bindings and numeric tolerances for both versions. Original automated verdicts remain visible below. <a href="evidence-audit.json">Audit evidence and limitations</a>. Do not present the frozen pass/fail difference as an effectiveness result.</p>')
    (out/'index.html').write_text(page)
    after={p:sha(p) for p in before}
    if before!=after:raise ValueError('Source submissions changed during publication')
    receipt={'publisher_sha256':sha(Path(__file__)),'scope':'CA-17 development publication only','source_hashes_before':before,'source_hashes_after':after,'sources_unchanged':True,'reruns':0,'regrading':False,'records':records}
    (out/'publication.json').write_text(json.dumps(receipt,indent=2)+'\n')
    return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--campaign',required=True);p.add_argument('--output',required=True);p.add_argument('--audit')
    a=p.parse_args();r=publish(a.campaign,a.output,a.audit);print(json.dumps({'records':len(r['records']),'sources_unchanged':r['sources_unchanged']}))
