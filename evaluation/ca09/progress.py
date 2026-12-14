"""Expose completion counts without treating an unfinished cohort as results."""
import argparse
import json
from pathlib import Path
import time


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root');p.add_argument('output');a=p.parse_args()
    root=Path(a.root);out=Path(a.output)
    protocol=json.loads((root/'protocol.json').read_text())
    total=len(protocol['tasks'])*len(protocol['hosts'])*len(protocol['arms'])*protocol['trials']
    while True:
        source=root/'summary.json'
        try:cases=json.loads(source.read_text())['cases'] if source.exists() else []
        except (ValueError,OSError):time.sleep(1);continue
        complete=(root/'input-integrity.json').exists() and len(cases)==total
        payload={'completed':len(cases),'total':total,'state':'awaiting review' if complete else 'running',
                 'updated_at_unix':time.time(),'note':'Completion counts only. The unfinished cohort is not a performance result.',
                 'source_commit':protocol['source_commit']}
        out.parent.mkdir(parents=True,exist_ok=True)
        tmp=out.with_suffix('.tmp');tmp.write_text(json.dumps(payload,indent=2)+'\n');tmp.replace(out)
        if complete:break
        time.sleep(10)


if __name__=='__main__':main()
