"""Publish preserved two-arm CA-18 results and resource evidence, without regrading."""
import argparse
import html
import json
from pathlib import Path
import shutil
import tempfile

from evaluation.expanded.run import sha,write
from evaluation.expanded.publish import copy_safe
from evaluation.expanded.visuals import prepare as prepare_visuals
from evaluation.reliability.audit_metadata import allow_extra_metadata
from evaluation.reliability.registry import EvidenceRegistry
from evaluation.workflows.publish import check_file


def publish(primary,output,audit,resources,mesh):
    root=Path(primary).resolve();out=Path(output).absolute()
    if out.exists() or out.is_symlink() or out.resolve().is_relative_to(root):raise ValueError('Fresh publication must be outside the frozen cohort')
    raw=(root/'summary.json').read_bytes();data=json.loads(raw);cases=data['cases']
    if len(cases)!=108 or not json.loads((root/'input-integrity.json').read_text())['passed']:raise ValueError('Complete verified-input cohort required')
    before={str(root/n):sha(root/n) for n in ('summary.json','protocol.json','input-integrity.json')}
    before.update({str(root/c['case_path']/'verification.json'):sha(root/c['case_path']/'verification.json') for c in cases})
    audit=json.loads(Path(audit).read_text());resources=json.loads(Path(resources).read_text())
    if audit['primary_summary_sha256']!=before[str(root/'summary.json')] or resources['source_summary_sha256']!=before[str(root/'summary.json')]:raise ValueError('Audit/resources must bind the exact frozen summary')
    out.mkdir(parents=True,exist_ok=False);notes=[];rows=[];copied={}
    def transfer(source,target,diagnostic=False):
        before=sha(source);redaction=copy_safe(source,target,diagnostic=diagnostic);after=sha(target)
        if not redaction and before!=after:raise ValueError('Copied source bytes changed')
        copied[str(target.relative_to(out))]={'source_sha256':before,'published_sha256':after,'diagnostic_redaction':bool(redaction)}

    # Rendering reads aliases of private cases, but writes ONLY this temporary
    # presentation directory. No visualizations or metadata added to primary.
    with tempfile.TemporaryDirectory(prefix='ca18-present-',dir=out.parent) as temp:
        stage=Path(temp);(stage/'pi').symlink_to(root/'pi',target_is_directory=True);(stage/'summary.json').write_bytes(raw)
        manifest=prepare_visuals(stage,mesh)
        for entry in manifest['cases']:
            if not entry['passed']:entry['recordingNote']='Diagnostic saved output; task binding is not established by the failed primary checks. '+entry['recordingNote']
        (stage/'visualizations/manifest.js').write_text('window.AutoCARPRunManifest='+json.dumps(manifest,separators=(',',':'),allow_nan=False)+';\n')
        shutil.copytree(stage/'visualizations',out/'visualizations')
        viewer=out/'visualizations/inspector.js'
        viewer.write_text(viewer.read_text().replace('    addExploreToolbar();','    // CA-18 uses its own case list; omit the legacy CA-12 demo toolbar.'))
    for c in cases:
        source=root/c['case_path'];ws=source/'workspace';dest=out/c['case_path'];dest.mkdir(parents=True)
        transfer(source/'verification.json',dest/'verification.json')
        transfer(source/'answer-and-trace.json',dest/'answer-and-trace.json',diagnostic=True)
        transfer(source/'timing.json',dest/'timing.json')
        write(dest/'raw-evidence.json',{'private_case':str(source),'frozen_verification_sha256':sha(source/'verification.json'),'recording_scope':'Actual saved-source diagnostic for this case. Raw binaries/logs remain private; no simulation or interpolation generated for publication.'})
        links=[f'<a href="{c["case_path"]}/verification.json">Checks</a>',f'<a href="{c["case_path"]}/answer-and-trace.json">Final response</a>']
        try:
            with allow_extra_metadata():reg=EvidenceRegistry(ws,cases[0].get('inputs',()))
            if reg.data.get('report'):
                pdf=reg.file(reg.data['report']['pdf']);report=pdf.parent
                if (report/'provenance.json').is_file():
                    prov=json.loads((report/'provenance.json').read_text())
                    for a in prov['artifacts']:
                        p=report/a['copied_path']
                        if not p.resolve().is_relative_to(report.resolve()) or sha(p)!=a['sha256']:raise ValueError('Report source hash mismatch')
                    # Retain full source bundles privately. Publish the exact
                    # submitted PDF and compact source indexes, avoiding large
                    # repeated activation arrays in the source repository.
                    files=[pdf,report/'provenance.json']
                    specfile=report/'report.json'
                    if specfile.is_file():files.append(specfile)
                    for p in files:check_file(p,report)
                    for p in files:transfer(p,dest/'agent-report'/p.relative_to(report))
                    write(dest/'agent-report/publication-scope.json',{'scope':'Exact submitted PDF and compact indexes. Full bound-source bundle retained privately on Spark.','private_report_root':str(report),'source_bundle_files':len([p for p in report.rglob('*') if p.is_file()]),'scientific_sources_rewritten':False})
                    links.append(f'<a href="{c["case_path"]}/agent-report/{pdf.name}">Agent PDF</a>')
                    links.append(f'<a href="{c["case_path"]}/agent-report/provenance.json">Source index</a>')
                else:
                    check_file(pdf,ws);transfer(pdf,dest/'agent-report.pdf');links.append(f'<a href="{c["case_path"]}/agent-report.pdf">Agent PDF</a>')
        except (ValueError,OSError,KeyError) as error:notes.append({'case':c['case_path'],'report_publication_note':type(error).__name__+': '+str(error)[:180]})
        for rel in set(c.get('plot_artifacts',{}).values())|{'figure.png','figure.csv'}:
            path=ws/rel
            if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(ws.resolve()) and path.stat().st_size<=20_000_000:
                check_file(path,ws);transfer(path,dest/'workspace'/rel)
        label='AutoCARP' if c['arm']=='autocarp' else 'Native';outcome='Passed' if c['passed'] else 'Failed'
        rows.append(f'<details data-host="pi" data-scale="{html.escape(c["family"])}" data-pass="{str(c["passed"]).lower()}" data-case-path="{html.escape(c["case_path"])}"><summary>{html.escape(c["task_id"])} · trial {c["trial"]} · {label} · {outcome} · {c["duration_s"]:.1f}s · {c["tool_calls"]} tools</summary><p>'+ ' · '.join(links)+'</p><p>'+html.escape(c.get('failure_class',''))+'</p></details>')
    manifest_path=out/'visualizations/manifest.js'
    manifest=json.loads(manifest_path.read_text().split('=',1)[1].rstrip(';\n'))
    for entry in manifest['cases']:
        if entry.get('figureUrl') and not (out/entry['figureUrl']).is_file():
            entry.pop('figureUrl');entry['recordingNote']+=' Submitted figure was unavailable for safe publication.'
    manifest_path.write_text('window.AutoCARPRunManifest='+json.dumps(manifest,separators=(',',':'),allow_nan=False)+';\n')
    write(out/'metadata-audit.json',audit);write(out/'resources.json',resources)
    # Keep only presentation-relevant protocol fields; private model endpoint
    # configurations and host inventory are never copied into the publication.
    write(out/'frozen-cases.json',{'source_summary_sha256':before[str(root/'summary.json')],'case_records':cases,'model':'Pi/local Ergo','recorded':108,'note':'Unchanged verdicts and measurements; presentation schema omits private runtime protocol configuration.'})
    g=resources['groups'];metrics=[]
    for title,key,stat in (('Passed /54',None,None),('Median seconds','duration_s','median'),('Median tool calls','tool_calls','median'),('Total output tokens','tokens_output','sum'),('Total cache-read tokens','tokens_cacheRead','sum'),('Total cache-write tokens','tokens_cacheWrite','sum')):
        vals=[str(g[a]['passed'])+'/54' if key is None else f'{g[a]["resources"][key][stat]:,.1f}' for a in ('native','autocarp')]
        metrics.append('<tr><th>'+title+'</th><td>'+vals[0]+'</td><td>'+vals[1]+'</td></tr>')
    page='''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>CA-18 · Frozen complete results</title><link rel="stylesheet" href="visualizations/inspector.css"><script src="visualizations/manifest.js" defer></script><script src="visualizations/inspector.js" defer></script><style>body{font:16px/1.6 system-ui;background:#f3f6f0;color:#163d39;margin:0}main{max-width:1180px;margin:auto;padding:28px 20px}section,details{background:white;border:1px solid #d3e2da;border-radius:12px;padding:18px;margin:14px 0}a{color:#126963}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:10px;border-bottom:1px solid #d3e2da}summary{cursor:pointer;font-weight:600}.scroll{overflow:auto}h1{line-height:1.2}p{max-width:90ch}</style></head><body><main><a href="../index.html">CA-18 stage</a><h1>108 completed attempts · frozen primary results</h1><section><h2>Primary score and resources</h2><p>Pi/local Ergo on Spark, 18 related task variants, three repeats per arm. Automated primary acceptance: AutoCARP 23/54 (42.6%),native 8/54 (14.8%). All failures retained; human scientific/visual review is pending.</p><div class="scroll"><table><thead><tr><th>Metric</th><th>Native</th><th>AutoCARP</th></tr></thead><tbody>'''+''.join(metrics)+'''</tbody></table></div></section><section><h2>A separate grading-contract audit</h2><p>Ignoring extra object metadata only gives AutoCARP 36/54, native 15/54. All other science,source-binding and recorded execution checks remain required. This post-hoc sensitivity analysis is not a plugin gain or replacement primary score. The new matched development experiment keeps the current primary checks fixed.</p><p><a href="metadata-audit.json">Both-arm audit</a> · <a href="frozen-cases.json">Unchanged case records</a></p></section><section><h2>Read costs with their limits</h2><p>Full-cohort and success-only distributions,paired contrasts,per-accepted-deliverable resources and usage coverage are in <a href="resources.json">resources.json</a>. Tokens are Pi/backend counters across requests; cached prefixes are repeatedly counted,not unique text. Missing reasoning or unfinished-response usage is not zero. Dollar/GPU compute costs are unknown. Wall time is not isolated simulation time.</p></section><section><h2>Inspect saved results side by side</h2><p>Expand any run,then choose Visualize outcome. Views show actual saved frames or traces. Failed or ambiguous output is diagnostic; missing recordings are labeled. The visualizer does not establish the requested protocol or physiological validity. Submitted PDFs are copied exactly; full bound-source report bundles stay private on Spark. No simulations rerun for this page.</p>'''+''.join(rows)+'''</section><section><h2>Provenance and scope</h2><p>Source and publication hashes: <a href="publication.json">publication receipt</a>. Prepared anatomy: Schuler &amp; Loewe, <a href="https://zenodo.org/records/4419783">Zenodo 4419783</a>, CC BY 4.0. Isotropic conductivities and placeholder fibers. Node clouds are sampled volume points,not epicardial surfaces. Correlated task variants/repeats and one model configuration do not establish general performance.</p></section></main></body></html>'''
    (out/'index.html').write_text(page)
    if any(sha(p)!=h for p,h in before.items()):raise RuntimeError('Frozen results changed during presentation')
    hashes={str(p.relative_to(out)):sha(p) for p in out.rglob('*') if p.is_file()}
    receipt={'source_summary_sha256':before[str(root/'summary.json')],'case_records':108,'primary_verdicts_changed':False,'source_hashes_before':before,'source_hashes_after':{str(p):sha(p) for p in before},'source_preserved':True,'assets':hashes,'copied_source_files':copied,'report_notes':notes,'scientific_visual_review':'pending','publisher_sha256':sha(__file__)}
    write(out/'publication.json',receipt);return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('primary','output','audit','resources','mesh'):p.add_argument('--'+key,required=True)
    a=p.parse_args();v=publish(a.primary,a.output,a.audit,a.resources,a.mesh);print(json.dumps({'cases':v['case_records'],'source_preserved':v['source_preserved'],'assets':len(v['assets']),'report_notes':len(v['report_notes'])}))
