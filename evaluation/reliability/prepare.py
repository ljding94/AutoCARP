"""Direct pinned-upstream references for the separately frozen CA-18 cohort."""
import argparse
from pathlib import Path
import shutil
import time
from evaluation.expanded import prepare as p
from evaluation.expanded.verify import measurements
from evaluation.reliability.design import designs


def create(output,mesh,pilot=False):
    root=Path(output).resolve();mesh=Path(mesh).resolve();root.mkdir(parents=True,exist_ok=False)
    started=time.time();identity=p.upstream_prepare.software_identity();expected={}
    for task in designs(pilot):
        directory=root/'tasks'/task['id'];kind=task['kind']
        for name,spec in task['components'].items():p._prepare_component(root,task,name,spec,mesh)
        if kind=='trace':
            source=next((directory/'slab').rglob('vm.igb'))
            raw,meta=p.select_clock(source.read_bytes(),first=7,stop=58,step=3)
            (directory/'trace.igb').write_bytes(raw)
            points=next((directory/'slab').rglob('*.pts'));shutil.copyfile(points,directory/'mesh.pts')
            meta.update(source_sha256=p.sha(source),fixture_sha256=p.sha(directory/'trace.igb'),mesh_sha256=p.sha(points))
            p.write(directory/'selection.json',meta)
        values=measurements(task,directory)
        if kind=='replay' or kind.startswith('workflow-'):values.update(original_preserved=True,numerical_replay_equal=True)
        expected[task['id']]=values
        p.write(root/'progress.json',{'state':'preparing','completed':len(expected),'planned':len(designs(pilot)),'task':task['id']})
    p.write(root/'expected.json',expected)
    p.write(root/'provenance.json',{'schema_version':1,'work_item':'CA-18','pilot':pilot,'designs':designs(pilot),
        'tutorial_revision':'885ef12eda22afe5545d4181e3b189923b54b76f','software':identity,
        'mesh_sha256':{ext:p.sha(mesh.with_suffix('.'+ext)) for ext in ('pts','elem','lon')},
        'coordinate_unit':'um','duration_s':time.time()-started,'reference_preparer_sha256':p.sha(__file__),
        'artifacts':{str(f.relative_to(root)):p.sha(f) for f in root.rglob('*') if f.is_file() and f.name!='progress.json'}})
    p.write(root/'progress.json',{'state':'complete','completed':len(expected),'planned':len(expected)})
    return expected


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True);parser.add_argument('--mesh',required=True);parser.add_argument('--pilot',action='store_true')
    args=parser.parse_args();create(args.output,args.mesh,args.pilot)
