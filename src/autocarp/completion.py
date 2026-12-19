"""One explicit study or provided-recording request to source-bound deliverables.

The agent still chooses the scientific protocol. This layer only coordinates
the existing managed core and never generates interpretation or changes inputs.
"""
import fcntl
import json
import math
from pathlib import Path
import time

from autocarp.science import ScienceError,fingerprint
from autocarp.workflow_export import workspace_path,relative,output_path,load_json,pointer_value
from autocarp.workflow_storage import write_json

COMPONENTS={'cell-pacing':'pacing','apd-restitution':'restitution','conduction-velocity':'calibration','niederer':'slab','organ-pacing':'heart'}


def _artifacts(root,index):
    paths={index};data=load_json(root/index)
    paths.update(data['plot'].values())
    paths.update(r['path'] for r in data['measurements'].values())
    for c in data['components'].values():
        paths.add(c['parameters']['path']);paths.update(c['outputs'].values());paths.update(c.get('replay_outputs',{}).values())
    paths.update(s['path'] for s in data.get('snapshots',[]))
    return {relative(p):fingerprint(root/relative(p)) for p in sorted(paths)}


def _finished(root,state,index,metrics,units):
    state.update(state='completed',artifacts=_artifacts(root,state['request']['output']))
    result={'state':'completed','workspace':str(root),'execution_kind':state['request']['mode'],'artifact_index':index,
            'measurements':metrics,'units':units,'simulation_started':state['request']['mode']=='simulation',
            'scientific_verification':'not_performed','next_action':{'action':'present_artifacts','index':index['path']},
            'instructions':'The requested data assembly is complete. Present this exact index and its figures; keep interpretation in your response or a separate file. Do not reconstruct or add keys to the index. For provided data, do not launch a replacement simulation. Independent numerical/physiological validation is separate.'}
    state['result']=result;write_json(root/'.autocarp-completion.json',state)
    return result


def complete_study(workspace,study_id=None,parameters=None,component_id=None,recording_path=None,output='completion.json',wait_s=20,timeout_s=900,budget_s=3600):
    """Resume the same immutable request, or complete supplied data without simulation."""
    root=workspace_path(workspace)
    from autocarp.study_contract import ensure_writable
    ensure_writable(root)
    for value,maximum,name in ((wait_s,30,'wait_s'),(timeout_s,3600,'timeout_s'),(budget_s,14400,'budget_s')):
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0 or value>maximum or (name!='wait_s' and value==0):raise ScienceError('Invalid bounded '+name)
    if (study_id is None)==(recording_path is None):raise ScienceError('Choose one explicit study_id or provided recording_path')
    relative(output)
    if recording_path is not None:
        if parameters not in (None,{}) or component_id not in (None,'recording'):raise ScienceError('Provided recordings do not take simulation parameters or simulated component IDs; their component is recording')
        if not isinstance(recording_path,str) or not recording_path:raise ScienceError('A provided recording path is required')
        path=Path(recording_path);path=path if path.is_absolute() else root/path
        request={'mode':'provided_recording_analysis','recording_path':str(path.absolute()),'output':output}
    else:
        from autocarp.study_contract import resolve_parameters
        resolve_parameters(study_id,parameters)
        request={'mode':'simulation','study_id':study_id,'parameters':parameters if parameters is not None else {},'component_id':component_id if component_id is not None else COMPONENTS[study_id],'output':output}
    # Canonical JSON comparison distinguishes changed types as well as values.
    serialized=json.dumps(request,sort_keys=True,allow_nan=False)
    marker=root/'.autocarp-completion.json';lock=root/'.autocarp-completion.lock'
    if marker.is_symlink() or lock.is_symlink():raise ScienceError('Completion state/lock must not be symlinks')
    with lock.open('a') as stream:
        try:fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as error:raise ScienceError('This completion request is busy; wait before polling it again') from error
        state=load_json(marker) if marker.exists() else None
        if state:
            if json.dumps(state.get('request'),sort_keys=True,allow_nan=False)!=serialized:raise ScienceError('Completion request changed; preserve this workspace and use a fresh one')
            if state.get('state')=='completed':
                if _artifacts(root,output)!=state['artifacts']:raise ScienceError('Completed artifacts changed; cached success refused')
                if study_id is not None:
                    from autocarp.workflows import manage_workflow
                    manage_workflow('brief',str(root))  # Check sealed raw arrays and inputs too.
                return state['result']
            if state.get('state')=='failed':raise ScienceError('Previous completion failed; inspect preserved evidence and use a fresh workspace for an explicit retry')
        else:
            output_path(root,output)  # Refuse overwrite/escape before scientific work.
            if study_id is not None:
                from autocarp.workflows import manage_workflow
                manage_workflow('create',str(root),{'schema_version':1,'title':study_id,'components':[{'id':request['component_id'],'study_id':study_id,'parameters':request['parameters']}]})
            state={'schema_version':1,'request':request,'state':'starting'};write_json(marker,state)
        try:
            if recording_path is not None:
                from autocarp.recording_bundle import recording_bundle
                result=recording_bundle(request['recording_path'],{'workspace':str(root),'output':output})
                return _finished(root,state,result['index'],result['metrics'],result['units'])
            from autocarp.workflows import manage_workflow
            job=(manage_workflow('poll',str(root)) if (root/'workflow-job.json').is_file()
                 else manage_workflow('advance',str(root),timeout_s=timeout_s,budget_s=budget_s))
            deadline=time.monotonic()+wait_s
            while job['state'] in ('queued','running') and time.monotonic()<deadline:
                job=manage_workflow('poll',str(root),wait_s=min(30,max(0,deadline-time.monotonic())),since_revision=job['revision'])
            if job['state']=='completed':
                brief=manage_workflow('brief',str(root));index=manage_workflow('export',str(root),export_options={'output':output,'require_replay':True})
                refs=brief['measurement_references'];documents={}
                metrics={};units={}
                for key,ref in refs.items():
                    if ref['path'] not in documents:documents[ref['path']]=load_json(root/ref['path'])
                    metrics[key]=pointer_value(documents[ref['path']],ref['pointer']);units[key]=ref['unit']
                return _finished(root,state,index,metrics,units)
            if job['state'] not in ('queued','running'):raise ScienceError('Managed execution did not complete; inspect its preserved private job status')
            state['state']='running';write_json(marker,state)
            return {'state':'running','workspace':str(root),'job':job,'next_action':{'tool':'complete_study','arguments':{'workspace':str(root),'study_id':study_id,'parameters':parameters,'component_id':component_id,'output':output,'wait_s':30,'timeout_s':timeout_s,'budget_s':budget_s}},'instructions':'Call complete_study again with the same request to wait and publish its exact index. Do not start another study or build the index manually.','scientific_verification':'not_performed'}
        except Exception as error:
            state.update(state='failed',error_type=type(error).__name__);write_json(marker,state)
            raise
