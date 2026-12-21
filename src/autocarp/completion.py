"""One explicit study or provided-recording request to source-bound deliverables.

The agent still chooses the scientific protocol. This layer only coordinates
the existing managed core and never generates interpretation or changes inputs.
"""
import fcntl
import json
import math
import os
from pathlib import Path
import time

from autocarp.science import ScienceError,fingerprint
from autocarp.workflow_export import workspace_path,relative,output_path,load_json,pointer_value
from autocarp.workflow_storage import write_json

COMPONENTS={'cell-pacing':'pacing','apd-restitution':'restitution','conduction-velocity':'calibration','niederer':'slab','organ-pacing':'heart'}


def _artifacts(root,index):
    paths={index};data=load_json(root/index)
    try:
        paths.update(data['plot'].values())
        paths.update(r['path'] for r in data['measurements'].values())
        for c in data['components'].values():
            paths.add(c['parameters']['path']);paths.update(c['outputs'].values());paths.update(c.get('replay_outputs',{}).values())
        paths.update(s['path'] for s in data.get('snapshots',[]))
    except (KeyError,TypeError,AttributeError) as error:raise ScienceError('Artifact index shape is invalid or changed; cached success refused') from error
    return {relative(p):fingerprint(root/relative(p)) for p in sorted(paths)}


def _finished(root,state,index,metrics,units):
    generated=root/state['request']['output']
    generated.chmod(generated.stat().st_mode & ~0o222)
    state.update(state='completed',artifacts=_artifacts(root,state['request']['output']))
    public_index={key:index[key] for key in ('status','path','sha256','bytes')}
    result={'state':'completed','workspace':str(root),'execution_kind':state['request']['mode'],'artifact_index':index,
            'measurements':metrics,'units':units,'simulation_started':state['request']['mode']=='simulation',
            'checks_performed':['Source-bound measurements and plots assembled from the actual outputs','Artifact references and integrity checked']+(['Original preservation and full-output replay equality checked'] if state['request']['mode']=='simulation' else ['Provided recording source bytes preserved; no simulation launched']),
            'validation_scope':'Actual-output measurements and artifact integrity. Independent reference acceptance and physiological validation are separate, outside this operation; they are not prerequisites for returning these requested artifacts.',
            'generated_index_read_only':True,'next_action':{'action':'finish','index':index['path']},
            'instructions':'This science/index operation is complete. If the user requested additional named answer/plot/report files, call deliver_workflow with those paths before replying; a requested report requires agent-authored narrative. Otherwise send a normal assistant text reply to the user with the index/figure links, requested quantities and limits. Finish means a reply without a tool call: do not use bash/echo/printf to announce completion or prepare the reply, and do not repeat already successful checks. The generated index is read-only; do not change permissions, overwrite it or add report/provenance metadata. Extra notes belong in the response or a separate file. A request to report a metric does not request a PDF. For supplied data, do not simulate an upstream protocol to validate the recording. Create a separate report only if the user explicitly requested a report document.'}
    result['artifact_index']=public_index
    state['result']=result;write_json(root/'.autocarp-completion.json',state)
    return result


def _complete_study(workspace,study_id=None,parameters=None,component_id=None,recording_path=None,output='completion.json',wait_s=20,timeout_s=900,budget_s=3600):
    """Resume the same immutable request, or complete supplied data without simulation."""
    root=workspace_path(workspace)
    from autocarp.study_contract import ensure_writable
    ensure_writable(root)
    for value,maximum,name in ((wait_s,30,'wait_s'),(timeout_s,3600,'timeout_s'),(budget_s,14400,'budget_s')):
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0 or value>maximum or (name!='wait_s' and value==0):raise ScienceError('Invalid bounded '+name)
    if (study_id is None)==(recording_path is None):raise ScienceError('Choose one explicit study_id or provided recording_path')
    relative(output)
    if output in {'.autocarp-completion.json','.autocarp-completion.lock','.workflow.lock','workflow.json','workflow-job.json','snapshot.json','original','attempts','analysis','figures','replay','reports','evidence'}:raise ScienceError('Output conflicts with reserved completion/workflow state')
    if recording_path is not None:
        if parameters not in (None,{}) or component_id not in (None,'recording'):raise ScienceError('Provided recordings do not take simulation parameters or simulated component IDs; their component is recording')
        if not isinstance(recording_path,str) or not recording_path:raise ScienceError('A provided recording path is required')
        path=Path(recording_path);path=Path(os.path.abspath(path if path.is_absolute() else root/path))
        try:relative(path.relative_to(root).as_posix())
        except ValueError as error:raise ScienceError('Provide the recording through a workspace input alias') from error
        if not path.is_file():raise ScienceError('Provided recording path does not exist')
        request={'mode':'provided_recording_analysis','recording_path':str(path),'output':output}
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


def _delivery_request(root, options, output, component, recording, completed=None):
    """Reject invalid destinations before new science; completed deliveries verify reuse."""
    from autocarp.workflow_delivery import _ALLOWED, _OUTPUTS, _fresh
    if not isinstance(options, dict) or set(options) - (_ALLOWED | {'primary_component'}):
        raise ScienceError('Unknown completion delivery option')
    if not _OUTPUTS.intersection(options):raise ScienceError('Request at least one answer, plot or report output')
    names = _OUTPUTS | {'receipt'}
    for key in names.intersection(options):relative(options[key])
    if 'measurements' in options:
        selected = options['measurements']
        if not isinstance(selected,list) or not selected or any(not isinstance(k,str) or not k for k in selected) or len(set(selected)) != len(selected):
            raise ScienceError('Choose unique actual measurement names')
    if 'primary_component' in options and (not isinstance(options['primary_component'],str) or not options['primary_component'] or options['primary_component'] != component):
        raise ScienceError('primary_component must name this completion component')
    if recording and {'report_directory','report_spec'}.intersection(options):
        raise ScienceError('Provided-recording delivery does not create narrative reports; use create_report')
    try:options = json.loads(json.dumps(options,sort_keys=True,allow_nan=False))
    except (TypeError,ValueError) as error:raise ScienceError('Completion delivery options must be finite JSON') from error
    if completed is None:
        marker = root/'.autocarp-completion.json'
        if marker.is_symlink():raise ScienceError('Completion state must not be a symlink')
        saved = load_json(marker) if marker.exists() else None
        completed = isinstance(saved,dict) and saved.get('state') == 'completed'
    targets = [root/options[key] for key in names.intersection(options)]
    if not completed and 'receipt' not in options:targets.append(output_path(root,prefix='delivery'))
    index = root/relative(output)
    for i,left in enumerate(targets):
        if left.is_relative_to(index) or index.is_relative_to(left):raise ScienceError('Delivery paths cannot overlap the artifact index')
        if any(left.is_relative_to(right) or right.is_relative_to(left) for right in targets[i+1:]):
            raise ScienceError('Delivery destinations cannot overlap')
    if not completed:
        for key in names.intersection(options):_fresh(root,options[key])
    return options


def complete_study(workspace,study_id=None,parameters=None,component_id=None,recording_path=None,output='completion.json',wait_s=20,timeout_s=900,budget_s=3600,delivery_options=None):
    """Complete science, then optionally publish named files using existing delivery."""
    if delivery_options is None:
        return _complete_study(workspace,study_id,parameters,component_id,recording_path,output,wait_s,timeout_s,budget_s)
    root = workspace_path(workspace)
    options = _delivery_request(root,delivery_options,output,
                               'recording' if recording_path is not None else component_id or COMPONENTS.get(study_id),
                               recording_path is not None)
    # This call owns/releases the completion lock. Delivery of a recording
    # revalidates completion recursively and must run only after it returns.
    result = _complete_study(workspace,study_id,parameters,component_id,recording_path,output,wait_s,timeout_s,budget_s)
    if result['state'] == 'running':
        result['next_action']['arguments']['delivery_options'] = options
        return result
    if result['state'] != 'completed':return result
    from autocarp.workflows import manage_workflow
    delivery = manage_workflow('deliver',str(root),delivery_options=options)
    result = {**result,'state':delivery['state'],'delivery':delivery,
              'next_action':delivery['next_action'],'instructions':delivery['instructions']}
    if delivery['state'] != 'completed':
        result['completion_action'] = {'tool':'complete_study','arguments':{
            'workspace':str(root),'study_id':study_id,'parameters':parameters,'component_id':component_id,
            'recording_path':recording_path,'output':output,'wait_s':wait_s,'timeout_s':timeout_s,
            'budget_s':budget_s,'delivery_options':options}}
    return result
