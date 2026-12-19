"""Check explicitly requested deliverables after managed scientific execution."""
import hashlib
import json
from pathlib import Path

from autocarp.science import ScienceError, fingerprint
from autocarp.workflow_export import export_evidence, load_json, workspace_path
from autocarp.workflow_facts import brief
from autocarp.workflow_storage import write_json
from autocarp.workflow_delivery import deliver_evidence, verify_delivery, _fresh, _OUTPUTS, _ALLOWED


def finish_delivery(root, data, options):
    root=workspace_path(root)
    if not isinstance(options, dict) or set(options)-(_ALLOWED|{'primary_component'}):
        raise ScienceError('Specify requested file paths in delivery_options')
    if not _OUTPUTS.intersection(options):raise ScienceError('Specify at least one requested answer, plot or report output')
    try:serialized=json.dumps(options,sort_keys=True,allow_nan=False)
    except (TypeError,ValueError) as error:raise ScienceError('Delivery options must be finite JSON') from error
    marker=root/('.autocarp-delivery-'+hashlib.sha256(serialized.encode()).hexdigest()+'.json')
    if marker.is_symlink():raise ScienceError('Delivery state cannot be a symlink')
    facts=brief(root,data)
    binding=hashlib.sha256(json.dumps({k:facts.get(k) for k in ('components','measurement_references','snapshot_references','report_paths')},sort_keys=True,allow_nan=False).encode()).hexdigest()
    if marker.exists():
        saved=load_json(marker);receipt=root/saved['result']['receipt']
        if saved.get('workflow_binding')!=binding:raise ScienceError('Workflow/report evidence changed; choose fresh delivery paths')
        if fingerprint(receipt)['sha256']!=saved['receipt_sha256']:raise ScienceError('Delivery receipt changed; cached success refused')
        verify_delivery(str(root),saved['result']['receipt'])
        return saved['result']
    # Path conflicts are detected before exporting any new index or copying files.
    for key in _OUTPUTS|{'receipt'}:
        if key in options:_fresh(root,options[key])
    if any(c['execution']!='completed' or c['analysis']!='completed' or c['replay']!='completed' for c in facts['components']):
        return {'state':'awaiting_execution','next_action':{'tool':'manage_workflow','params':{'action':'advance','workspace':str(root)}},'instructions':'Complete the frozen plan with advance/poll, then call delivery again. No requested report has been published.'}
    needs_report=bool({'report_directory','report_spec'} & set(options))
    if needs_report and not facts['report_paths']:
        return {'state':'awaiting_narrative','workspace':str(root),'facts':facts['components'],
                'narrative_path':facts['narrative_path'],'narrative_template':facts['narrative_template'],
                'next_action':{'tool':'manage_workflow','params':{'action':'report','workspace':str(root),'narrative_path':facts['narrative_path']}},
                'instructions':'Execution/analysis/replay finished, but the requested scientific report is still missing. Write your own five narrative fields using these measured facts, run the returned report action, then call delivery again with the same requested paths. Do not claim the complete request is finished yet.'}
    opts={k:v for k,v in options.items() if k!='primary_component'}
    export={'primary_component':options.get('primary_component'),'require_replay':True,'require_report':needs_report}
    if export['primary_component'] is None:export.pop('primary_component')
    if 'measurements' in opts:export['measurements']=opts['measurements']
    index=export_evidence(root,facts,export)
    result=deliver_evidence(str(root),Path(index['path']).resolve().relative_to(root).as_posix(),opts)
    receipt=verify_delivery(str(root),result['receipt'])
    result.update(state='completed',delivered=receipt['delivered'],
                  next_action={'action':'finish'},
                  instructions='All explicitly requested files are delivered and source-bound. Send a normal assistant reply with these links and interpretation. Preserve originals, indexes and receipts. File delivery does not establish independent physiological validity.')
    write_json(marker,{'request':options,'workflow_binding':binding,'receipt_sha256':result['sha256'],'result':result})
    return result


def finish_recording_delivery(root, options):
    """Use the existing analysis-only completion; never start a simulation."""
    root=workspace_path(root)
    if not isinstance(options,dict) or set(options)-(_ALLOWED|{'primary_component'}):raise ScienceError('Invalid recording delivery options')
    if {'report_directory','report_spec'} & set(options):raise ScienceError('Recording delivery does not create narrative reports; use create_report with an agent-authored spec')
    if options.get('primary_component','recording')!='recording':raise ScienceError('Analysis-only data uses component recording; upstream protocol names remain provenance')
    state=load_json(root/'.autocarp-completion.json');request=state.get('request',{})
    if state.get('state')!='completed' or request.get('mode')!='provided_recording_analysis':raise ScienceError('Complete the provided-recording analysis first')
    from autocarp.completion import complete_study
    complete_study(str(root),recording_path=request['recording_path'],output=request['output'])
    serialized=json.dumps(options,sort_keys=True,allow_nan=False);marker=root/('.autocarp-delivery-'+hashlib.sha256(serialized.encode()).hexdigest()+'.json')
    if marker.is_symlink():raise ScienceError('Delivery state cannot be a symlink')
    if marker.exists():
        saved=load_json(marker)
        if fingerprint(root/saved['result']['receipt'])['sha256']!=saved['receipt_sha256']:raise ScienceError('Delivery receipt changed')
        verify_delivery(str(root),saved['result']['receipt']);return saved['result']
    result=deliver_evidence(str(root),request['output'],{k:v for k,v in options.items() if k!='primary_component'})
    delivered=verify_delivery(str(root),result['receipt'])['delivered']
    result.update(state='completed',delivered=delivered,next_action={'action':'finish'},instructions='Requested analysis files are delivered. Reply with links and limits; no new simulation was started.')
    write_json(marker,{'receipt_sha256':result['sha256'],'result':result})
    return result
