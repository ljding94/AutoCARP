"""Export actual scientific artifacts without agent-written registry bookkeeping."""
import copy
import json
from pathlib import Path,PurePosixPath
import re

from autocarp.science import ScienceError,fingerprint
from autocarp.study_contract import ensure_writable


# Shared with provided-recording bundles. Only this explicit raw recording input
# may be external; managed evidence references always stay inside the workspace.
def relative(value):
    if not isinstance(value,str) or not value or '\x00' in value or '\\' in value:
        raise ScienceError('Expected a normalized relative POSIX path')
    if PurePosixPath(value).is_absolute() or any(p in ('','.','..') for p in value.split('/')):
        raise ScienceError('Expected a normalized relative POSIX path')
    return value


def workspace_path(workspace):
    try:root=Path(workspace)
    except TypeError as error:raise ScienceError('Workspace must be an absolute path') from error
    if not root.is_absolute() or root.is_symlink() or not root.is_dir():raise ScienceError('An existing absolute non-symlink workspace is required')
    return root.resolve()


def inside(root,value,directory=False):
    lexical=root/relative(value)
    try:p=lexical.resolve(strict=True)
    except (OSError,RuntimeError) as error:raise ScienceError('Evidence path does not exist') from error
    if not p.is_relative_to(root) or not (p.is_dir() if directory else p.is_file()):raise ScienceError('Evidence must remain inside the workspace')
    return p


def output_path(root,value=None,prefix='evidence-index'):
    if value is None:
        for i in range(1,10000):
            path=root/f'{prefix}-{i:03d}.json'
            if not path.exists() and not path.is_symlink():return output_path(root,path.name,prefix)
        raise ScienceError('No fresh evidence index version available')
    name=relative(value)
    if name.split('/')[0] in ('original','replay','attempts','inputs'):raise ScienceError('Put derived evidence outside original and input trees')
    path=root/name;current=root
    for part in Path(name).parts:
        current=current/part
        if current.is_symlink():raise ScienceError('Output path cannot traverse a symlink')
    if not path.resolve().is_relative_to(root) or path.exists():raise ScienceError('Evidence output must be fresh and confined')
    ensure_writable(path)
    return path


def load_json(path):
    def unique(pairs):
        value={}
        for k,v in pairs:
            if k in value:raise ScienceError('Duplicate JSON key')
            value[k]=v
        return value
    def bad(_):raise ScienceError('Evidence JSON must be finite')
    try:
        if path.stat().st_size>20*1024*1024:raise ScienceError('Evidence JSON exceeds 20 MiB')
        value=json.loads(path.read_text(encoding='utf-8'),object_pairs_hook=unique,parse_constant=bad)
        json.dumps(value,allow_nan=False)
        return value
    except (OSError,UnicodeError,ValueError,RecursionError) as error:
        raise ScienceError('Evidence source is not bounded finite UTF-8 JSON') from error


def pointer_value(value,pointer):
    if not isinstance(pointer,str) or (pointer and not pointer.startswith('/')) or re.search(r'~(?:[^01]|$)',pointer):raise ScienceError('Invalid RFC6901 pointer')
    if pointer=='':return value
    try:
        for raw in pointer[1:].split('/'):
            key=raw.replace('~1','/').replace('~0','~')
            if isinstance(value,list):
                if not re.fullmatch('0|[1-9][0-9]*',key):raise ScienceError('Invalid array pointer')
                value=value[int(key)]
            elif isinstance(value,dict):value=value[key]
            else:raise ScienceError('Pointer traverses a scalar')
    except (KeyError,IndexError,ValueError) as error:raise ScienceError('Evidence pointer target is missing') from error
    return value


def write_index(path,payload):
    raw=(json.dumps(payload,indent=2,allow_nan=False)+'\n').encode('utf-8');path.parent.mkdir(parents=True,exist_ok=True)
    try:
        with path.open('xb') as f:f.write(raw)
    except FileExistsError as error:raise ScienceError('Evidence output already exists; use a fresh path') from error
    return {'status':'exported',**fingerprint(path),'scientific_verification':'not_performed'}


def export_evidence(workspace,brief,options=None):
    root=workspace_path(workspace)
    if options is not None and not isinstance(options,dict):raise ScienceError('Export options must be an object')
    opts=options or {};allowed={'output','primary_component','component_aliases','measurements','require_replay','require_report'}
    if set(opts)-allowed:raise ScienceError('Unknown evidence export option')
    for flag in ('require_replay','require_report'):
        if flag in opts and not isinstance(opts[flag],bool):raise ScienceError('Export requirement flags must be boolean')
    path=output_path(root,opts.get('output'));components=brief.get('components')
    if not isinstance(components,list) or not components:raise ScienceError('No study components to export')
    ids=[c['id'] for c in components]
    if len(set(ids))!=len(ids):raise ScienceError('Duplicate component IDs')
    primary=opts.get('primary_component',ids[0] if len(ids)==1 else None)
    if primary not in ids:raise ScienceError('Choose primary_component from the actual study component IDs')
    aliases=opts.get('component_aliases',{})
    if not isinstance(aliases,dict) or set(aliases)-set(ids):raise ScienceError('Unknown component alias source')
    names=[aliases.get(k,k) for k in ids]
    if any(not isinstance(k,str) or not re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,47}',k) for k in names) or len(set(names))!=len(names):raise ScienceError('Component aliases must be unique simple names')
    documents={}
    def ref_value(ref,unit=False):
        keys={'path','pointer','unit'} if unit else {'path','pointer'}
        if not isinstance(ref,dict) or set(ref)!=keys:raise ScienceError('Invalid evidence reference shape')
        if unit and (not isinstance(ref['unit'],str) or not ref['unit'].strip()):raise ScienceError('Measurement unit is required')
        p=inside(root,ref['path'])
        if p not in documents:documents[p]=load_json(p)
        return pointer_value(documents[p],ref['pointer'])
    def scalar_or_list(value):
        if isinstance(value,dict):return False
        return all(scalar_or_list(v) for v in value) if isinstance(value,list) else value is None or isinstance(value,(str,bool,int,float))
    exported={}
    for c,cid in zip(components,names):
        if c.get('execution')!='completed' or c.get('analysis')!='completed':raise ScienceError('Complete all requested study analyses before export')
        if not isinstance(ref_value(c.get('parameter_reference')),dict):raise ScienceError('Resolved parameter reference must select an object')
        item={'parameters':copy.deepcopy(c['parameter_reference']),'outputs':copy.deepcopy(c.get('output_paths'))}
        for key,source in (('outputs','output_paths'),('replay_outputs','replay_output_paths')):
            values=c.get(source)
            if key=='replay_outputs' and not values:continue
            if not isinstance(values,dict) or not values:raise ScienceError('Component outputs must be a nonempty map')
            for role,value in values.items():
                if not isinstance(role,str) or not role:raise ScienceError('Output role is invalid')
                inside(root,value)
            item[key]=copy.deepcopy(values)
        if opts.get('require_replay'):
            equality=c.get('numerical_equality')
            if c.get('replay')!='completed' or c.get('original_preserved') is not True or not isinstance(equality,dict) or not equality or any(v is not True for v in equality.values()) or not item.get('replay_outputs'):raise ScienceError('Complete and verify the requested replay before export')
        exported[cid]=item
    available=brief.get('measurement_references',{});selected=opts.get('measurements',list(available))
    if not isinstance(selected,list) or not selected or any(not isinstance(k,str) or k not in available or k in brief.get('ambiguous_measurements',[]) for k in selected) or len(set(selected))!=len(selected):raise ScienceError('Choose existing unambiguous measured quantities')
    measurements={}
    for name in selected:
        ref=available[name]
        if not scalar_or_list(ref_value(ref,True)):raise ScienceError('Measurement must select an actual scalar or list')
        measurements[name]=copy.deepcopy(ref)
    primary_plot=next(c['primary_plot'] for c in components if c['id']==primary)
    if not isinstance(primary_plot,dict) or set(primary_plot)!={'png','csv'}:raise ScienceError('Primary plot needs PNG and CSV')
    for value in primary_plot.values():inside(root,value)
    payload={'schema_version':1,'status':'complete','components':exported,'measurements':measurements,'plot':copy.deepcopy(primary_plot)}
    snapshots=brief.get('snapshot_references',[])
    if snapshots:
        for snap in snapshots:
            if not isinstance(snap,dict) or set(snap)!={'root','path','pointer'}:raise ScienceError('Invalid snapshot reference')
            inside(root,snap['root'],True)
            value=ref_value({k:snap[k] for k in ('path','pointer')})
            if not isinstance(value,dict) or not value or any(not isinstance(k,str) or not isinstance(v,str) or not re.fullmatch('[a-fA-F0-9]{64}',v) for k,v in value.items()):raise ScienceError('Snapshot must reference a file-hash mapping')
        payload['snapshots']=copy.deepcopy(snapshots)
    elif opts.get('require_replay'):raise ScienceError('Requested replay requires an original snapshot')
    report=brief.get('report_paths')
    if report:
        if not isinstance(report,dict) or not {'pdf','spec'}<=set(report) or set(report)-{'pdf','spec','html'}:raise ScienceError('Invalid report paths')
        for value in report.values():inside(root,value)
        payload['report']=copy.deepcopy(report)
    elif opts.get('require_report'):raise ScienceError('Complete the requested narrative report before export')
    receipt=write_index(path,payload)
    receipt['reference_sources']=[fingerprint(p) for p in sorted(documents)]
    receipt['definition']='Complete artifact index, not independent numerical or physiological acceptance.'
    return receipt
