"""Post-hoc CA-18 metadata-rule audit. Never changes primary verdicts or files.

Only unknown object keys rejected by the frozen registry's _exact are ignored.
All required keys, types, safe paths, units, values, simulation arrays, report
bindings and recorded agent/execution/integrity gates remain required. This
answers a grading-contract question, not an AutoCARP improvement question.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from unittest.mock import patch


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


@contextmanager
def allow_extra_metadata():
    """Single-process audit scope; keep the frozen required-field validator."""
    from evaluation.reliability import registry
    original_exact=registry._exact;ignored=[]
    def tolerant(obj,required,optional=frozenset(),where='object'):
        if isinstance(obj,dict):
            allowed=set(required)|set(optional);extra=sorted(set(obj)-allowed)
            if extra:ignored.append({'where':where,'keys':extra})
            obj={k:v for k,v in obj.items() if k in allowed}
        return original_exact(obj,required,optional,where)
    with patch.object(registry,'_exact',tolerant):yield ignored


def audit(primary,output):
    from evaluation.reliability import registry,verify
    root=Path(primary).resolve();out=Path(output).absolute()
    if out.exists() or out.is_symlink() or out.resolve().is_relative_to(root):raise ValueError('Fresh audit output must be outside the primary cohort')
    summary=root/'summary.json';data=json.loads(summary.read_text());cases=data['cases'];protocol=data['protocol']
    if len(cases)!=protocol['planned_attempts'] or len(cases)!=108:raise ValueError('Audit the complete 108-case cohort together')
    expected_sources=protocol['evaluator_source_sha256']
    for module in (registry,verify):
        source=Path(module.__file__);recorded=[v for k,v in expected_sources.items() if k.endswith('/evaluation/reliability/'+source.name)]
        if len(recorded)!=1 or sha(source)!=recorded[0]:raise ValueError('Registry/grader differs from frozen evaluator')
    bound=[summary,root/'protocol.json',root/'input-integrity.json',Path(registry.__file__),Path(verify.__file__)]
    bound += [root/c['case_path']/'verification.json' for c in cases]
    before={str(p):sha(p) for p in bound}
    tasks={t['id']:t for t in protocol['tasks']};records=[]
    for case in cases:
        ws=root/case['case_path']/'workspace'
        with allow_extra_metadata() as ignored:result=verify.grade(tasks[case['task_id']],ws)
        lifecycle={k:v for k,v in case['checks'].items() if k in ('project_isolation_selftest','agent_finished','no_live_case_processes','valid_timing','inputs_unchanged')}
        required={'project_isolation_selftest','agent_finished','no_live_case_processes','valid_timing','inputs_unchanged'}
        if set(lifecycle)!=required:raise ValueError('Missing frozen execution/integrity gate')
        passed=result['passed'] and all(v is True for v in lifecycle.values())
        records.append({'case_path':case['case_path'],'task_id':case['task_id'],'family':case['family'],'arm':case['arm'],'trial':case['trial'],
            'frozen_passed':case['passed'],'frozen_checks':case['checks'],'posthoc_metadata_tolerant_passed':bool(passed),
            'posthoc_checks':result['checks'],'recorded_lifecycle_checks':lifecycle,'posthoc_details':result['check_details'],
            'ignored_extra_metadata':ignored,'primary_verdict_changed':False})
    after={str(p):sha(p) for p in bound}
    if before!=after:raise ValueError('Frozen evidence changed during read-only audit')
    totals={}
    for arm in ('native','autocarp'):
        rows=[c for c in records if c['arm']==arm]
        totals[arm]={'total':len(rows),'frozen_passed':sum(c['frozen_passed'] for c in rows),'posthoc_metadata_tolerant_passed':sum(c['posthoc_metadata_tolerant_passed'] for c in rows),
            'records_with_ignored_metadata':sum(bool(c['ignored_extra_metadata']) for c in rows)}
    result={'posthoc':True,'scope':'Read-only, both-arm sensitivity audit of extra metadata rejection, not a product gain or replacement primary score',
        'primary_summary_sha256':before[str(summary)],'auditor_sha256':sha(__file__),'source_hashes_before':before,'source_hashes_after':after,
        'sources_unchanged':True,'primary_verdicts_changed':False,'agent_reruns':0,'totals':totals,'cases':records,
        'limits':['One rule changed post hoc: ignore unknown object metadata fields. Required fields and all scientific/execution gates preserved.',
                  'No relaxed numerical tolerances, path aliases, component names, report claims, snapshot chronology or agent budget checks.',
                  'This estimates grading-rule sensitivity; it cannot establish an improvement of AutoCARP.',
                  'The public contract did not explicitly ban all extra metadata fields. Future evaluations must specify this behavior prospectively.']}
    out.parent.mkdir(parents=True,exist_ok=True)
    with out.open('x') as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--primary',required=True);p.add_argument('--output',required=True);args=p.parse_args();v=audit(args.primary,args.output);print(json.dumps({'sources_unchanged':v['sources_unchanged'],'totals':v['totals']}))
