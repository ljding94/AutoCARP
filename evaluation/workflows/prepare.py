"""Direct pinned-upstream references for the two CA-17 development protocols."""
import argparse
import json
from pathlib import Path
from evaluation.ca09 import prepare as upstream
from evaluation.expanded import prepare as components


def create(output, mesh):
    root=Path(output).resolve();root.mkdir(parents=True,exist_ok=False)
    (root/'software.json').write_text(json.dumps(upstream.software_identity(),indent=2)+'\n')
    components._cv(root/'calibration',{'parameters':{'model':'tenTusscherPanfilov','resolution_um':200,'velocity_m_per_s':.52,'converge':1}})
    components._slab(root/'slab',{'parameters':{'dx_um':500,'dt_us':15,'duration_ms':65}})
    components._organ(root/'heart',Path(mesh),{'parameters':{'dt_us':100,'duration_ms':200},'cell':{'parameters':{'model':'DrouhardRoberge','bcl_ms':400,'duration_ms':1600}}})
    return root


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True);p.add_argument('--mesh',required=True)
    a=p.parse_args();create(a.output,a.mesh)
