"""Publish compact CA-09 evidence; large simulation files remain under runs/."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import shutil

from evaluation.ca09.report import build_report
from evaluation.ca09.artifacts import find as find_artifact


def redact(text):
    # Some upstream simulator builds print a credential-bearing build URL.
    return re.sub(r'(https?://)[^\s/<>\"\']+@',r'\1[redacted]@',text)


def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return {'sha256':h.hexdigest(),'bytes':path.stat().st_size}


def publish(root,destination,previews=None):
    root=Path(root).resolve();destination=Path(destination).resolve()
    summary=json.loads((root/'summary.json').read_text())
    if summary['protocol'].get('preflight'):raise ValueError('Preflight is not scored performance evidence')
    if (root/'run-status.json').exists() and json.loads((root/'run-status.json').read_text()).get('state')!='complete_awaiting_review':
        raise ValueError('Interrupted cohorts cannot be published as comparative results')
    expected=len(summary['protocol']['tasks'])*len(summary['protocol']['hosts'])*len(summary['protocol']['arms'])*summary['protocol']['trials']
    if len(summary['cases'])!=expected:raise ValueError('Primary cohort is incomplete')
    integrity=json.loads((root/'input-integrity.json').read_text())
    if not integrity['passed']:raise ValueError('Shared benchmark inputs changed')
    destination.mkdir(parents=True,exist_ok=True)
    for name in ('summary.json','protocol.json','input-integrity.json','input-fingerprints.json','review-notes.json','controls-summary.json','instrumentation-recovery.json'):
        if (root/name).is_file():(destination/name).write_text(redact((root/name).read_text()))
    controls=json.loads((root/'controls-summary.json').read_text()) if (root/'controls-summary.json').exists() else {'cases':[]}
    if (root/'controls/protocol.json').exists():
        (destination/'controls').mkdir(exist_ok=True)
        (destination/'controls/protocol.json').write_text(redact((root/'controls/protocol.json').read_text()))
    for c in [*summary['cases'],*controls['cases']]:
        source=root/c['case_path'];target=destination/c['case_path'];target.mkdir(parents=True,exist_ok=True)
        for name in ('verification.json','answer-and-trace.json','tool-calls.json'):
            (target/name).write_text(redact((source/name).read_text()))
        output=target/'workspace';output.mkdir(exist_ok=True)
        for name in ('answer.json','figure.png','figure.csv','figure.pdf','figure.json','plot.py','analysis.py','analysis.md','snapshot.json'):
            p=source/'workspace'/name
            if name.startswith('figure.'):
                try:p=find_artifact(source/'workspace',name)
                except ValueError:continue
            if not p.is_file() or p.is_symlink():continue
            if p.stat().st_size>2_000_000:continue
            dest=output/p.relative_to(source/'workspace');dest.parent.mkdir(parents=True,exist_ok=True)
            if p.suffix in ('.png','.pdf'):shutil.copy2(p,dest)
            else:dest.write_text(redact(p.read_text(errors='replace')))
        raw={name:digest(source/name) for name in ('events.jsonl','stderr.log')}
        artifacts={}
        for tree in ('original','replay'):
            directory=source/'workspace'/tree
            for p in directory.rglob('*'):
                if p.is_file() and not p.is_symlink():artifacts[str(p.relative_to(source/'workspace'))]=digest(p)
        (target/'raw-evidence.json').write_text(json.dumps({'local_case':str(source),'host_logs':raw,
            'simulation_artifacts':artifacts,'note':'Full raw files stay in the local runs/ archive. This publication contains checks, answers, tool calls, and artifact hashes; credential-bearing URL userinfo is redacted.'},indent=2)+'\n')
    preview=Path(previews).resolve() if previews else root
    for name in ('cell','restitution','cable','slab','organ'):
        for ext in ('.png','.pdf'):
            p=preview/(name+ext)
            if p.is_file() and p!=destination/p.name:shutil.copy2(p,destination/p.name)
    for name in ('organ.gif','scientific-provenance.json','plotted-samples.npz'):
        p=preview/name
        if p.is_file() and p!=destination/name:shutil.copy2(p,destination/name)
    build_report(destination)
    html=(destination/'index.html').read_text()
    # Retain an independent standalone view and add the project-tracker shell.
    (destination/'benchmark.html').write_text(html)
    html=html.replace('<main>','<main class="frame stage-page" data-stage="CA-09"><nav><a href="../../index.html">Control center</a></nav><p class="notice" id="notice" role="status">Loading stage…</p><article id="stage" hidden>')
    html=html.replace('</main>','</article></main>')
    html=html.replace('<style>','<link rel="stylesheet" href="../../styles.css?v=3"><script src="../../dashboard.js?v=3" defer></script><style>',1)
    (destination/'index.html').write_text(html)
    print('Published:',destination)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root');p.add_argument('destination');p.add_argument('--previews')
    a=p.parse_args();publish(a.root,a.destination,a.previews)
