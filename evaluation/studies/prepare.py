"""Prepare independent CA-14 development expectations from pinned upstream runs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

from evaluation.ca09 import oracle as o


def assemble(reference_root, restitution_file):
    """Read independent direct-upstream outputs; never import AutoCARP science."""
    import numpy as np
    old=Path(reference_root);header=o.find_header(old/'cell-heldout');m=o.cell(header,400);c=o.calcium(header,400)
    replay={'original_preserved':True,'numerical_replay_equal':True}
    cell={'pacing':{'complete_beats':m['complete_beats'],'last_apd90_ms':m['last_apd90_ms'],'last_peak_vm_mv':m['last_peak_vm_mv'],'last_peak_cai_um':c['last_peak_cai_um']},'restitution':o.restitution(restitution_file),'replay':replay}
    row=np.loadtxt(old/'cv-tune/upstream/results.dat',ndmin=2)[-1];vm=o.find_vm(old/'niederer');info,t,v=o.igb(vm);act=o.activation(vm)
    tissue={'calibration':{'speed_m_per_s':float(row[0]),'intracellular_conductivity_S_per_m':float(row[1]),'extracellular_conductivity_S_per_m':float(row[2])},'slab':{'nodes':int(v.shape[1]),'frames':int(v.shape[0]),'time_end_ms':float(t[-1]),'last_activation_ms':act['last_activation_ms']},'replay':replay}
    vm=o.find_vm(old/'chain-organ');info,t,v=o.igb(vm)
    organ={'state_transfer':{'state_model':'DrouhardRoberge','state_loaded':True,'frame_zero_vm_mv':float(v[0,0]),'time_end_ms':float(t[-1]),'all_initial_nodes_match':True},'activation':o.activation(vm),'replay':replay}
    return {'cell':cell,'tissue':tissue,'organ':organ}


def prepare(reference_root, output):
    root=Path(reference_root).resolve();out=Path(output).resolve()
    if out.exists():raise ValueError('Choose a fresh direct-reference directory')
    prior=json.loads((root/'preparation.json').read_text())
    from evaluation.ca09.prepare import software_identity
    identity=software_identity()
    for relative,digest in prior['artifacts'].items():
        if o.sha(root/relative)!=digest:raise ValueError('Retained reference artifact changed: '+relative)
    # The retained reference packet must correspond to the exact component
    # protocols used here. It is not an arbitrary numerical baseline.
    expected_parameters={
        'cell-heldout':{'--imp':'tenTusscherPanfilov','--bcl':'400','--duration':'1600'},
        'cv-tune':{'--model':'tenTusscherPanfilov','--resolution':'200','--velocity':'.55','--converge':'1'},
        'niederer':{'--dx':'500','--dt':'20','--tend':'60'},
        'chain-cell':{'--imp':'DrouhardRoberge','--bcl':'500','--duration':'1000'},
    }
    for name,expected in expected_parameters.items():
        manifest=json.loads((root/name/'study.json').read_text());params=manifest['parameters']
        for key,value in expected.items():
            actual=params.get(key)
            if key=='--velocity':same=float(actual)==float(value)
            else:same=str(actual)==value
            if not same:raise ValueError(f'Reference protocol differs: {name} {key}')
    script=Path(os.environ['AUTOCARP_OPENCARP_ROOT'])/'share/examples/01_EP_single_cell/02B_APD_restitution/run.py'
    pin='a180acffad407af673b5a6a5b5c3d44c06928c2fae6e5940f057839ee24ff26b'
    if o.sha(script)!=pin:raise ValueError('Restitution tutorial differs from pinned revision')
    out.mkdir(parents=True)
    command=[os.environ['AUTOCARP_CARPUTILS_PYTHON'],str(script),'--ID','simulation','--imp','tenTusscherPanfilov','--BCL','500','--prebeats','5','--nbeats','3','--CI0','300','--CI1','500','--CIinc','100']
    with (out/'stdout.log').open('wb') as stdout,(out/'stderr.log').open('wb') as stderr:
        completed=subprocess.run(command,cwd=out,stdout=stdout,stderr=stderr,timeout=120)
    if completed.returncode:raise RuntimeError('Direct restitution reference failed; private logs retained')
    rest=next(out.rglob('*_APD_restitution.dat'));values=assemble(root,rest)
    (out/'expected.json').write_text(json.dumps(values,indent=2,allow_nan=False)+'\n')
    sources={str(p):o.sha(p) for p in [root/'preparation.json',rest,*[root/n/'study.json' for n in expected_parameters]]}
    (out/'provenance.json').write_text(json.dumps({'scope':'Independent development acceptance references; no scored agent results.','reference_root':str(root),'new_restitution_command':command,'tutorial_revision':'885ef12eda22afe5545d4181e3b189923b54b76f','tutorial_sha256':pin,'software':identity,'retained_reference_software':prior.get('software'),'source_hashes':sources,'oracle_sha256':o.sha(Path(o.__file__)),'absolute_tolerances':{'APD_ms':.11,'other_values':.001,'CV_target_m_per_s':.0002}},indent=2)+'\n')
    return values


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--references',required=True);p.add_argument('--output',required=True)
    a=p.parse_args();prepare(a.references,a.output)
