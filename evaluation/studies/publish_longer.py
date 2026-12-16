"""Publish the longer ventricular follow-up beside its preserved 30 ms study."""
import argparse
import hashlib
from html import escape
import json
from pathlib import Path
import shutil

from evaluation.studies.publish import publish


def build(run, output, references, provenance):
    root=Path(run);out=Path(output)
    records=publish([root],out)
    if len(records)!=1 or records[0]['study_id']!='organ':
        raise ValueError('The longer follow-up requires one organ attempt')
    r=records[0];base=r['published_path']+'/report/'
    prov=json.loads((out/base/'provenance.json').read_text())
    original_root=Path(prov['spec']['original_path']).parent.parent
    for _ in Path(r['case_path']).parts:original_root=original_root.parent
    r['publication_input_cache']=r['source_run'];r['source_run']=str(original_root)
    (out/'results.json').write_text(json.dumps({'scope':'development_nonbenchmark','cases':records},indent=2,allow_nan=False)+'\n')
    movie=next(a['copied_path'] for a in prov['artifacts'] if a['role']=='animation')
    side=next(a for a in prov['artifacts'] if Path(a['original_path']).name=='propagation.json')
    clock=json.loads((out/base/side['copied_path']).read_text())
    times=clock['recorded_times_ms'];count=len(times)
    if times!=list(range(0,301,5)) or clock['playback_fps']!=10:
        raise ValueError('CA-15 presentation requires the recorded 0–300 ms/5 ms movie at 10 fps')
    extended=json.loads((root/'extended-checks.json').read_text())
    if not all(extended.get(k) is True for k in ('agent_acceptance','reference_vm_byte_equal','reference_state_hash_equal')):
        raise ValueError('The independently checked extended study is not ready for publication')
    measured=r['independent_measurements'];activated=measured['activation']['activated_nodes'];unactivated=measured['activation']['unactivated_nodes'];nodes=activated+unactivated
    for source,name in ((references,'reference-expected.json'),(provenance,'reference-provenance.json'),(root/'extended-checks.json','extended-checks.json')):
        shutil.copyfile(source,out/name)
    checks=''.join('<li>'+('Pass' if okay else 'Fail')+': '+escape(name.replace('_',' '))+'</li>' for name,okay in r['checks'].items())
    from PIL import Image
    stills=out/'stills';stills.mkdir(exist_ok=False)
    snapshots=[]
    with Image.open(out/base/movie) as image:
        if image.n_frames!=count:raise ValueError('Movie frame count differs from saved source clock')
        for index in (0,count//3,2*count//3,count-1):
            image.seek(index);target=stills/f'frame-{index}.png'
            image.convert('RGB').save(target,optimize=True)
            snapshots.append({'frame':index,'time_ms':times[index],'path':str(target.relative_to(out)),'sha256':hashlib.sha256(target.read_bytes()).hexdigest()})
    (out/'snapshots.json').write_text(json.dumps({'source_gif':base+movie,'source_gif_sha256':hashlib.sha256((out/base/movie).read_bytes()).hexdigest(),'snapshots':snapshots},indent=2)+'\n')
    strip=''.join(f'<figure><img src="{a["path"]}" alt="Saved voltage frame at {a["time_ms"]:g} ms"><figcaption>{a["time_ms"]:g} ms</figcaption></figure>' for a in snapshots)
    status='Independent checks passed' if r['passed'] else 'Checks need attention'
    (out/'index.html').write_text('''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>CA-15 · Longer ventricular propagation</title><link rel="icon" href="data:,"><link rel="stylesheet" href="../../styles.css?v=3"><script src="../../dashboard.js?v=3" defer></script><style>
.stage-page{max-width:1200px}.movies{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}.movie{padding:1rem;background:#fff;border:1px solid #c8d8d1;border-radius:14px;min-width:0}.movie img{width:100%;height:auto;background:#f7faf8}.movie h3{line-height:1.25}.movie p{font-size:.9rem}.metrics{display:flex;flex-wrap:wrap;gap:.7rem}.metrics strong{display:block;font-size:1.6rem;color:#116d64}.metric{padding:1rem;background:#eaf4ef;border-radius:10px;flex:1;min-width:140px}.snapshots{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:.5rem}.snapshots figure{margin:0;text-align:center}.snapshots img{width:100%}.snapshots figcaption{font-weight:700;color:#116d64}.lead{max-width:75ch;font-size:1.1rem}.button{font-weight:700}article{overflow-wrap:anywhere}summary{min-height:0;padding:.7rem 0}@media(max-width:700px){.movies{grid-template-columns:1fr}.snapshots{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style></head><body><main class="frame stage-page" data-stage="CA-15"><nav><a href="../../index.html">Control center</a> · <a href="../ca-14/index.html">All three agent studies</a></nav><p class="notice" id="notice" role="status">Loading stage…</p><article id="stage" hidden><h2>Watch the wave travel farther</h2><p class="lead">The original 30 ms movie showed the beginning of propagation. This follow-up records 300 ms with the same prepared ventricular anatomy, Drouhard–Roberge model, paced-cell preparation, conductivity, stimulus and 100 us integration step. Pi with local Ergo ran AutoCARP on Spark and wrote a new report.</p>
<div class="metrics"><div class="metric"><strong>'''+str(count)+'''</strong>actual saved frames</div><div class="metric"><strong>'''+f'{times[-1]:g}'+''' ms</strong>simulation window</div><div class="metric"><strong>'''+f'{100*activated/nodes:.1f}%'+'''</strong>nodes crossed 0 mV</div></div>
<h2>Original and longer observation</h2><div class="movies"><section class="movie"><h3>Original · 0–30 ms</h3><img src="../ca-14/studies/organ/report/assets/propagation-movie.gif" alt="Original seven recorded ventricular voltage frames from 0 to 30 ms"><p>7 saved frames, 5 ms apart. Playback: 2 frames/s; 3.5 s loop.</p><p><a href="../ca-14/studies/organ/report/report.html">Original report and source data</a></p></section><section class="movie"><h3>Longer · 0–'''+f'{times[-1]:g}'+''' ms</h3><a href="'''+base+'''report.html"><img src="'''+base+movie+'''" alt="Longer ventricular voltage evolution using actual saved frames"></a><p>'''+str(count)+''' saved frames, 5 ms apart. Playback: 10 frames/s; '''+f'{count/10:g}'+''' s loop.</p><p><a class="button" href="'''+base+'''report.html">Inspect the new agent report</a> · <a href="'''+base+'''report.pdf">Agent PDF</a> · <a href="'''+base+movie+'''">Open movie</a></p></section></div>
<p><strong>Simulation time and playback time differ.</strong> These two loops run independently. Both show actual saved membrane voltage (mV), using the same fixed −90 to +40 mV color range and the same deterministic sample of up to 8,000 volume nodes. No invented frames or interpolated motion. These are point clouds, not anatomical surface renderings.</p>
<h2>Four moments from the longer movie</h2><div class="snapshots">'''+strip+'''</div><p>Exact frames extracted from the agent’s GIF. <a href="snapshots.json">Frame times and source hashes</a>.</p><h2>What the saved data show</h2><p>'''+f'{activated:,} of {nodes:,} nodes crossed 0 mV during this recording; {unactivated:,} remained unactivated at this threshold. First crossing: {measured["activation"]["first_activation_ms"]:.3f} ms; last observed crossing: {measured["activation"]["last_activation_ms"]:.3f} ms.'+''' A longer observation window does not by itself establish physiological validity or convergence. The mesh is coarse, conductivities are isotropic, and its fibers are placeholders.</p><p><strong>'''+status+'''</strong>. The independent upstream reference reused the preserved compatible CA-14 cell state; the agent regenerated its cell state and executed a fresh 300 ms heart simulation and replay. Full Vm recordings and initial-state hashes were compared separately. The direct reference's first seven frames equal the preserved 30 ms recording.</p><p><a href="studies/organ/verification.json">Independent raw checks</a> · <a href="extended-checks.json">Full-field/reference comparisons</a> · <a href="reference-provenance.json">Pinned simulator, command and state provenance</a> · <a href="reference-expected.json">Independent measurements</a> · <a href="studies/organ/protocol.json">Agent brief and limits</a> · <a href="studies/organ/plan.json">Agent plan</a> · <a href="results.json">Recorded attempt</a> · <a href="review.json">Human review</a> · <a href="../ca-14/scientific-attribution.json">Mesh attribution</a></p><details><summary>All agent-study acceptance checks</summary><ul>'''+checks+'''</ul></details><p>This is a development demonstration, separate from frozen CA-12 native-agent comparison rates. The original 30 ms study, all prior reports and raw recordings are preserved; raw simulator outputs remain on Spark.</p></article></main></body></html>''')
    return records


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('run','output','references','provenance'):parser.add_argument('--'+name,required=True)
    args=parser.parse_args();build(args.run,args.output,args.references,args.provenance)
