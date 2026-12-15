"""Separately labeled sign-convention sensitivity; never rewrite primary grades."""
import argparse
import datetime
import json
from pathlib import Path

from evaluation.ca09 import oracle

FIELDS=('last_two_peak_difference_mv','last_two_peak_difference_cai_um')


def register(root):
    root=Path(root);p=root/'sensitivity-protocol.json'
    if p.exists():raise ValueError('Sensitivity registration already exists')
    current=json.loads((root/'summary.json').read_text())
    record={'registered_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'primary_cases_completed_at_registration':len(current['cases']),
        'classification':'Secondary sensitivity motivated during the run; not preregistered primary scoring.',
        'reason':'Peak-difference field names did not explicitly specify magnitude versus signed difference. An early treatment attempt reported a signed value (and also failed APD and completion).',
        'rule':'Accept either sign for the named peak differences by comparing absolute magnitude. All other fields, tolerances, raw-artifact checks, budgets, and completion requirements stay identical.',
        'fields':list(FIELDS),'applies_to':'Both arms, both hosts, all tasks and repetitions with these fields.',
        'preservation':'Primary verification.json and primary pass rates are retained unchanged.'}
    p.write_text(json.dumps(record,indent=2)+'\n');print(p)


def analyze(root):
    root=Path(root);registration=json.loads((root/'sensitivity-protocol.json').read_text())
    summary=json.loads((root/'summary.json').read_text());protocol=summary['protocol']
    total=len(protocol['tasks'])*len(protocol['hosts'])*len(protocol['arms'])*protocol['trials']
    if len(summary['cases'])!=total or not (root/'input-integrity.json').exists():raise ValueError('Wait for the complete primary cohort')
    tasks={t['id']:t for t in protocol['tasks']};cases=[]
    for c in summary['cases']:
        expected=tasks[c['task_id']]['expected'];answer=c.get('answer',{})
        numeric=all(oracle.close(abs(answer[k]) if k in FIELDS and isinstance(answer.get(k),(int,float)) and not isinstance(answer[k],bool) else answer.get(k),v,.11 if 'apd' in k else .001) for k,v in expected.items())
        checks={**c['checks'],'reported_measurements':numeric}
        passed=all(checks.values())
        cases.append({'host':c['host'],'arm':c['arm'],'case_path':c['case_path'],
            'primary_passed':c['passed'],'sign_tolerant_passed':passed,'changed':c['passed']!=passed})
    groups=[]
    for host in protocol['hosts']:
        for arm in protocol['arms']:
            group=[c for c in cases if c['host']==host and c['arm']==arm]
            groups.append({'host':host,'arm':arm,'total':len(group),'primary_passes':sum(c['primary_passed'] for c in group),
                'sign_tolerant_passes':sum(c['sign_tolerant_passed'] for c in group)})
    (root/'sensitivity.json').write_text(json.dumps({'registration':registration,'groups':groups,'cases':cases},indent=2)+'\n')
    print(json.dumps(groups,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('operation',choices=['register','analyze']);p.add_argument('root');a=p.parse_args()
    (register if a.operation=='register' else analyze)(a.root)
