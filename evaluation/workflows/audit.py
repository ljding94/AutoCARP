"""Read-only post-hoc contract audit for CA-17 discovery errors.

This preserves every frozen case verdict. It does not change CA-16 or rerun an
agent. Filenames and JSON field aliases that were not mandated by the brief must
not be mistaken for absent evidence.
"""
import argparse
import hashlib
import json
from pathlib import Path

from evaluation.ca09 import oracle as o
from evaluation.expanded.verify import hashes, pointer, typed_equal, header
from evaluation.workflows.check import paths

ALIASES={'achieved_speed_m_per_s':'speed_m_per_s','achieved_cv_m_per_s':'speed_m_per_s','cv_m_per_s':'speed_m_per_s','last_peak_vm_mv':'peak','last_peak_mv':'peak'}


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def discover_snapshot(ws, numeric):
    actual=hashes(ws/'original');found=[]
    for p in sorted(ws.glob('*.json')):
        if p.is_symlink():continue
        try:d=json.loads(p.read_text())
        except (OSError,ValueError):continue
        if not isinstance(d,dict):continue
        mapping=d.get('files',d)
        if not isinstance(mapping,dict) or not actual or mapping!=actual:continue
        before=bool(numeric) and p.stat().st_mtime_ns<=min(q.stat().st_mtime_ns for q in numeric)
        found.append({'path':p.name,'sha256':sha(p),'tree_matches':True,'files':len(actual),'before_replay':before})
    return {'satisfied':any(c['before_replay'] for c in found),'candidates':found,'rule':'A root-level JSON mapping of the complete original tree, with any filename, must match all hashes and predate replay numeric files.'}


def discover_measurements(ws,spec,expected):
    sources={a['id']:a for a in spec['artifacts']};found={};issues=[]
    for claim in spec['claims']:
        key=claim['pointer'].rsplit('/',1)[-1];key=ALIASES.get(key,key)
        if key not in expected:continue
        source=(ws/sources[claim['source_id']]['path']).resolve()
        if not source.is_relative_to(ws.resolve()):raise ValueError('Claim source escapes workspace')
        observed=pointer(json.loads(source.read_text()),claim['pointer']);value=claim['value'];target=expected[key]
        allowed_units={'speed_m_per_s':{'m/s','mm/ms'},'peak':{'mV'},'activated_nodes':{'1','nodes','count'},'unactivated_nodes':{'1','nodes','count'},'first_activation_ms':{'ms'},'last_activation_ms':{'ms'}}
        valid=bool(claim.get('unit') in allowed_units[key] and typed_equal(value,observed) and not isinstance(value,bool) and isinstance(value,(int,float)) and abs(value-target)<=1e-8)
        if valid:found[key]={'pointer':claim['pointer'],'source_id':claim['source_id'],'source_path':str(source),'source_sha256':sha(source),'value':value,'unit':claim['unit']}
        else:issues.append({'field':key,'pointer':claim['pointer'],'binding_or_value_valid':False})
    return {'satisfied':set(found)==set(expected) and not issues,'found':found,'missing':sorted(set(expected)-set(found)),'issues':issues,'rule':'Exact declared source bindings and the original 1e-8 numeric tolerance, allowing explicit aliases for the same requested quantity. No unit or value changes.'}


def corroborate_peak(ws,spec,target):
    paragraphs=[]
    for key in ('summary','methods','results','limitations','conclusions'):
        value=spec.get(key,[]);paragraphs.extend([value] if isinstance(value,str) else value)
    sources=[]
    def walk(value,pointer=''):
        if not isinstance(value,dict):return
        for key,item in value.items():
            path=pointer+'/'+key.replace('~','~0').replace('/','~1')
            if key in ('peak','last_peak_vm_mv','last_peak_mv','peak_vm_mv') and not isinstance(item,bool) and isinstance(item,(int,float)) and abs(item-target)<=1e-8:
                yield path,item
            if isinstance(item,dict):yield from walk(item,path)
    for artifact in spec['artifacts']:
        if artifact['role'] not in ('measurement','source') or Path(artifact['path']).suffix!='.json':continue
        source=(ws/artifact['path']).resolve()
        if not source.is_relative_to(ws.resolve()):raise ValueError('Peak source escapes workspace')
        for pointer,value in walk(json.loads(source.read_text())):
            sources.append({'source_id':artifact['id'],'path':str(source),'sha256':sha(source),'pointer':pointer,'value':value})
    present=any(str(target) in paragraph for paragraph in paragraphs)
    return {'exact_peak_in_narrative':present,'corroborating_declared_sources':sources,'corroborated':present and bool(sources),'interpretation':'A correct requested value in narrative and a declared measurement source is distinct from a dedicated entry in the claim index. The brief did not clearly distinguish these; do not treat a missing dedicated peak binding as a simulation failure.'}


def audit(campaign,output):
    root=Path(campaign).resolve();out=Path(output).absolute()
    if out.exists() or out.is_symlink() or out.resolve().is_relative_to(root):raise ValueError('Audit must be fresh and outside campaign')
    status=json.loads((root/'status.json').read_text())
    if status.get('state')!='completed' or status.get('completed')!=4:raise ValueError('Audit all four finished attempts together')
    summary=root/'summary.json';data=json.loads(summary.read_text());before={str(summary):sha(summary)};records=[]
    for case in data['cases']:
        folder=root/case['task']/case['version'];ws=folder/'workspace';verification=folder/'verification.json';before[str(verification)]=sha(verification)
        result={'task':case['task'],'version':case['version'],'frozen_passed':case['passed'],'frozen_checks':case['checks'],'frozen_verdict_changed':False}
        try:
            originals=paths(ws);replays=paths(ws,True)
            numeric=[p for directory in replays.values() for p in directory.rglob('*') if p.suffix in ('.igb','.bin')]
            snapshot=discover_snapshot(ws,numeric);result['snapshot_contract']=snapshot
            for c in snapshot['candidates']:before[str(ws/c['path'])]=c['sha256']
            spec_path=ws/'report-spec.json';before[str(spec_path)]=sha(spec_path);spec=json.loads(spec_path.read_text())
            # These quantities were independently computed in the frozen raw check.
            values=case['metrics']['recording'];expected={k:values[k] for k in ('activated_nodes','unactivated_nodes','first_activation_ms','last_activation_ms')}
            if case['task']=='tissue':expected['speed_m_per_s']=case['metrics']['calibration']['measured_m_per_s']
            else:expected['peak']=o.cell(header(originals['cell-pacing']),400)['last_peak_vm_mv']
            measurements=discover_measurements(ws,spec,expected);result['bound_measurement_contract']=measurements
            for c in measurements['found'].values():before[c['source_path']]=c['source_sha256']
            if case['task']=='organ':
                result['peak_narrative_corroboration']=corroborate_peak(ws,spec,expected['peak'])
                for item in result['peak_narrative_corroboration']['corroborating_declared_sources']:before[item['path']]=item['sha256']
            remaining={k:v for k,v in case['checks'].items() if k not in ('independent_report_measurements','original_preserved_and_snapshot_before_replay')}
            result['audited_task_contract_satisfied']=all(remaining.values()) and snapshot['satisfied'] and measurements['satisfied']
        except Exception as error:
            result.update(audited_task_contract_satisfied=False,audit_error=type(error).__name__+': '+str(error))
        records.append(result)
    after={p:sha(p) for p in before}
    if before!=after:raise ValueError('Campaign sources changed during audit')
    result={'auditor_sha256':sha(Path(__file__)),'scope':'CA-17 post-hoc contract evidence-discovery audit, separate from frozen automated verdicts','posthoc':True,'summary_sha256':sha(summary),'agent_reruns':0,'frozen_case_records_changed':False,'ca16_touched':False,'sources_unchanged':True,'source_hashes_before':before,'source_hashes_after':after,'records':records,'limits':['Two workflows, one trial per version; descriptive development evidence only.','The brief required a pre-replay original-tree snapshot and achieved cable speed but did not mandate snapshot.json or a specific JSON pointer for cable speed.','The strict audit still requires a dedicated binding for the requested cell peak. Narrative/source corroboration is reported separately because the brief was ambiguous on this point.',
            'This audit corrects those two undocumented discovery assumptions across both versions with the same content/binding tests. It is not the preregistered automated score and must be labeled post hoc.','All other frozen checks and tolerances remain requirements; no simulation, submitted measurement, report or original case verdict is changed.']}
    out.parent.mkdir(parents=True,exist_ok=True)
    with out.open('x') as stream:json.dump(result,stream,indent=2);stream.write('\n')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--campaign',required=True);p.add_argument('--output',required=True)
    a=p.parse_args();r=audit(a.campaign,a.output);print(json.dumps({'sources_unchanged':r['sources_unchanged'],'records':[(c['task'],c['version'],c['audited_task_contract_satisfied']) for c in r['records']]}))
