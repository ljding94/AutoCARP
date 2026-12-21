"""One frozen explicit workflow request over existing managed stages; no new science."""
import fcntl
import hashlib
import json
import math
from pathlib import Path
import time

from autocarp.science import ScienceError, fingerprint
from autocarp.workflow_export import workspace_path, relative, inside, load_json, output_path
from autocarp.workflow_storage import write_json
from autocarp.workflows import manage_workflow, _create
from autocarp.workflow_reports import validate_inline_narrative


def _canonical(value):
    try:return json.dumps(value,sort_keys=True,allow_nan=False)
    except (TypeError,ValueError) as error:raise ScienceError('Workflow request must be finite JSON') from error


def _binding(facts):
    return hashlib.sha256(_canonical({k:facts.get(k) for k in ('components','measurement_references','snapshot_references','report_paths')}).encode()).hexdigest()


def _ledger(root, facts, report=None, index=None):
    """Bind actual outputs plus all original/copied report and authored sources."""
    paths = set()
    def name(path):
        p = Path(path)
        return relative(p.relative_to(root).as_posix() if p.is_absolute() else path)
    def add(path):paths.add(name(path))
    def check(path, expected):
        observed = fingerprint(inside(root,name(path)))
        if any(observed[k] != expected[k] for k in ('sha256','bytes')):raise ScienceError('Report source/copy changed from its provenance')
        add(path)
    if index:add(index)
    for component in facts['components']:
        for key in ('output_paths','replay_output_paths','primary_plot'):
            for path in component.get(key,{}).values():add(path)
        for key in ('measurement_file',):
            if component.get(key):add(component[key])
        if component.get('parameter_reference'):add(component['parameter_reference']['path'])
    for ref in facts['measurement_references'].values():add(ref['path'])
    for ref in facts['snapshot_references']:add(ref['path'])
    for component in load_json(root/'workflow.json')['components']:
        if component['analysis']:
            for path in component['analysis'][-1].get('artifacts',[]):add(path)
    if report:
        for key in ('report','html','pdf','provenance'):check(report[key]['path'],report[key])
        for path in report['assets'].values():add(path)
        provenance = load_json(inside(root,relative(Path(report['provenance']['path']).relative_to(root).as_posix())))
        check(provenance['spec']['original_path'],provenance['spec'])
        for artifact in provenance['artifacts']:
            check(artifact['original_path'],artifact);check(str(Path(report['output_dir'])/artifact['copied_path']),artifact)
        check(report['agent_narrative_source']['path'],report['agent_narrative_source'])
    if len(paths)>1000:raise ScienceError('Too many completion evidence paths')
    return {name:fingerprint(inside(root,name)) for name in sorted(paths)}


def _pending(root, state, status, **details):
    arguments = {'workspace':str(root),**state['request'],'wait_s':30}
    if status == 'running' and state.get('narrative') is not None:arguments['narrative'] = state['narrative']
    for key in ('facts','job'):
        if key in details:details[key] = {k:v for k,v in details[key].items() if k not in ('next_action','instructions','narrative_path','narrative_template')}
    return {'state':status,'workspace':str(root),**details,
            'next_action':{'tool':'complete_workflow','arguments':arguments},
            'instructions':('Resume this same request; no new scientific run is created.' if status == 'running' else
                            'Write your own five narrative fields from these actual facts, add narrative to the returned arguments and resume. No report is complete yet.')}


def complete_workflow(workspace, plan, delivery_options=None, narrative=None, wait_s=20, timeout_s=900, budget_s=3600):
    """Create once, advance/poll once, then optionally report/deliver; repeats verify."""
    root = workspace_path(workspace)
    for value,minimum,maximum,positive in ((wait_s,0,30,False),(timeout_s,0,3600,True),(budget_s,1,14400,False)):
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<minimum or value>maximum or (positive and value==0):
            raise ScienceError('Invalid bounded workflow wait/timeout/budget')
    plan = json.loads(_canonical(plan))
    marker = root/'.autocarp-workflow-completion.json';lock = root/'.autocarp-workflow-completion.lock'
    if marker.is_symlink() or lock.is_symlink():raise ScienceError('Workflow completion state/lock cannot be symlinks')
    previous = load_json(marker) if marker.exists() else None
    if previous is not None:
        candidate_request = {'plan':plan,'delivery_options':delivery_options,'timeout_s':float(timeout_s),'budget_s':float(budget_s)}
        if not isinstance(previous,dict) or _canonical(previous.get('request')) != _canonical(candidate_request):
            raise ScienceError('Workflow completion request changed; use its original plan/output request')
    if previous is None:
        if (root/'.autocarp-completion.json').exists():raise ScienceError('Cannot adopt another completion request')
        _create(root,plan,dry_run=True)
    if delivery_options is not None:
        from autocarp.completion import _delivery_request
        ids = [c['id'] for c in plan['components']]
        primary = delivery_options.get('primary_component') if isinstance(delivery_options,dict) else None
        if primary is None and len(ids)==1:primary = ids[0]
        if primary not in ids:raise ScienceError('Choose an explicit primary_component for multi-component file delivery')
        index_name = previous['index'] if previous and previous.get('phase')=='completed' else output_path(root,prefix='evidence-index').name
        delivery_options = _delivery_request(root,delivery_options,index_name,primary,False,
                                            completed=bool(previous and previous.get('phase') in ('completed','delivering')))
    needs_report = bool(delivery_options and {'report_directory','report_spec'} & set(delivery_options))
    if narrative is not None:
        if not needs_report:raise ScienceError('Inline narrative requires explicit report output paths')
        narrative = validate_inline_narrative(narrative)
    request = {'plan':plan,'delivery_options':delivery_options,'timeout_s':float(timeout_s),'budget_s':float(budget_s)}
    with lock.open('a') as stream:
        try:fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as error:raise ScienceError('This workflow completion request is busy') from error
        state = load_json(marker) if marker.exists() else None
        if state is None:
            created = manage_workflow('create',str(root),plan)
            state = {'schema_version':1,'request':request,'workflow_plan_sha256':created['plan_sha256'],'phase':'created','narrative':narrative}
            write_json(marker,state)
        elif _canonical(state['request']) != _canonical(request):raise ScienceError('Workflow completion request changed; use its original plan/output request')
        workflow = load_json(root/'workflow.json') if not (root/'workflow.json').is_symlink() else {}
        if (workflow.get('plan_sha256') != state['workflow_plan_sha256'] or workflow.get('title') != plan['title']
                or type(workflow.get('schema_version')) is not int or workflow['schema_version'] != plan['schema_version']):
            raise ScienceError('Workflow completion ownership/protocol changed')
        if state['phase'] in ('failed','reporting'):raise ScienceError('Previous workflow/report was failed or interrupted; inspect preserved evidence; no automatic retry')
        if narrative is not None and narrative != state.get('narrative'):
            if state.get('report'):raise ScienceError('Completed report narrative changed; preserve the existing report')
            state['narrative'] = narrative;write_json(marker,state)
        checkpoint_phase = state['phase']
        try:
            if state['phase']=='completed':
                facts = manage_workflow('brief',str(root))
                if delivery_options:
                    from autocarp.workflow_delivery import verify_delivery
                    delivery = state['result']['delivery'];receipt = fingerprint(inside(root,delivery['receipt']))
                    if any(receipt[k] != delivery[k] for k in ('sha256','bytes')):raise ScienceError('Delivery receipt changed; cached success refused')
                    verify_delivery(str(root),delivery['receipt'])
                if _binding(facts) != state['facts_binding'] or _ledger(root,facts,state.get('report'),state.get('index')) != state['artifacts']:
                    raise ScienceError('Workflow completion evidence changed; cached success refused')
                return state['result']
            pointer = root/'workflow-job.json'
            if state.get('job_id') and (not pointer.exists() or load_json(pointer).get('job_id') != state['job_id']):
                raise ScienceError('Workflow job ownership checkpoint changed')
            job = manage_workflow('poll',str(root)) if pointer.exists() else manage_workflow('advance',str(root),timeout_s=timeout_s,budget_s=budget_s)
            state['job_id'] = job.get('job_id');write_json(marker,state)
            deadline = time.monotonic()+wait_s
            while job['state'] in ('queued','running') and time.monotonic()<deadline:
                job = manage_workflow('poll',str(root),wait_s=min(30,max(0,deadline-time.monotonic())),since_revision=job['revision'])
            if job['state'] in ('queued','running'):return _pending(root,state,'running',job=job)
            if job['state']!='completed':raise ScienceError('Managed workflow did not complete; inspect its preserved job status; no automatic retry')
            state['phase'] = 'science_completed';write_json(marker,state)
            facts = manage_workflow('brief',str(root))
            science_artifacts = _ledger(root,facts)
            if 'science_artifacts' in state and science_artifacts != state['science_artifacts']:
                raise ScienceError('Workflow analysis/plot sources changed after scientific completion')
            state['science_artifacts'] = science_artifacts;write_json(marker,state)
            if needs_report and not state.get('report'):
                authored = state.get('narrative');attempt = state.get('report_attempt')
                if authored is None or (attempt and attempt['narrative']==authored):
                    return _pending(root,state,'awaiting_narrative',facts=facts,narrative_template=facts['narrative_template'],report_preflight=attempt.get('result') if attempt else None)
                state['phase'] = 'reporting';write_json(marker,state)
                report = manage_workflow('report',str(root),narrative=authored)
                state['report_attempt'] = {'narrative':authored,'result':report};state['phase'] = 'science_completed'
                if report.get('status')!='rendered':
                    write_json(marker,state)
                    return _pending(root,state,'awaiting_narrative',facts=facts,narrative_template=facts['narrative_template'],report_preflight=report)
                state['report'] = report;write_json(marker,state)
                facts = manage_workflow('brief',str(root))
            delivery = None
            if delivery_options:
                state['phase'] = 'delivering';write_json(marker,state)
                delivery = manage_workflow('deliver',str(root),delivery_options=delivery_options)
                if delivery.get('state')!='completed':raise ScienceError('Requested files are not delivered; inspect existing workflow stages')
                from autocarp.workflow_delivery import verify_delivery
                state['index'] = verify_delivery(str(root),delivery['receipt'])['source_index']['path']
            result = {'state':'completed','workspace':str(root),'facts':{k:v for k,v in facts.items() if k not in ('next_action','instructions','narrative_path','narrative_template')},'delivery':delivery,
                      'artifact_index':fingerprint(inside(root,state['index'])) if state.get('index') else None,
                      'next_action':{'action':'finish'},'validation_scope':'Actual-output analysis, replay equality/preservation and source-bound requested artifacts; independent reference/physiological validation is separate.',
                      'instructions':'Requested workflow artifacts are complete. Reply normally with links, facts and limitations; preserve originals and do not repeat successful checks.'}
            state.update(phase='completed',facts_binding=_binding(facts),artifacts=_ledger(root,facts,state.get('report'),state.get('index')),result=result)
            write_json(marker,state);return result
        except Exception as error:
            if isinstance(error,ScienceError) and str(error).startswith('Workflow is busy'):
                state['phase'] = checkpoint_phase
                if checkpoint_phase != 'completed':write_json(marker,state)
                return _pending(root,state,'running')
            if checkpoint_phase == 'completed':raise
            state.update(phase='failed',error=str(error));write_json(marker,state);raise
