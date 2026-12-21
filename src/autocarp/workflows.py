"""Managed, resumable bookkeeping around agent-chosen scientific protocols.

No narrative generation or independent reference acceptance occurs here.
"""
import json
import hashlib
import math
import os
from pathlib import Path
import re

from autocarp.science import ScienceError, fingerprint
from autocarp.study_contract import resolve_parameters, ensure_writable
from autocarp.workflow_storage import write_json, hashes, seal, verify_seal, locked, read_snapshot

ACTIONS = ('create', 'run', 'analyze', 'replay', 'context', 'report', 'status', 'recover', 'brief', 'advance', 'poll', 'export', 'deliver')
RESERVED = ('original', 'attempts', 'analysis', 'figures', 'replay', 'reports', 'evidence', 'snapshot.json', 'workflow.json', 'workflow-job.json')


def _load(root):
    data = json.loads((root / 'workflow.json').read_text())
    # Treat serialized paths as untrusted; every managed directory is confined.
    for item in data['components']:
        for attempt in item['attempts']:
            _confined(root, attempt['path'])
    return data


def _confined(root, relative):
    path = root / relative
    if not isinstance(relative, str) or Path(relative).is_absolute() or '..' in Path(relative).parts:
        raise ScienceError('Managed artifact path must stay within the workspace')
    if not path.resolve().is_relative_to(root) or any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(root)):
        raise ScienceError('Managed artifact path escapes the workspace or uses a symlink')
    return path


def _save(root, data):
    write_json(root / 'workflow.json', data)


def _plan_digest(data):
    frozen = [{k:v for k,v in c.items() if k not in ('attempts','analysis','replays')} for c in data['components']]
    return hashlib.sha256(json.dumps(frozen,sort_keys=True,allow_nan=False).encode()).hexdigest()


def _check(root, data):
    if data.get('plan_sha256') != _plan_digest(data):
        raise ScienceError('Frozen workflow protocol changed; create a new workflow for new parameters')
    for item in data['components']:
        for attempt in item['attempts']:
            if attempt.get('seal'):
                verify_seal(_confined(root, attempt['path']), attempt['seal'])
    if (root / 'snapshot.json').exists():
        snapshot,_ = read_snapshot(root / 'snapshot.json')
        if hashes(root / 'original') != snapshot:
            raise ScienceError('Original simulation tree differs from the pre-replay snapshot')
    for item in data['components']:
        for replay in item['replays']:
            if replay.get('seal'):
                verify_seal(_confined(root,replay['path']),replay['seal'])
        for source in item['input_sources']:
            if fingerprint(source['path'])['sha256'] != source['sha256']:
                raise ScienceError('Frozen external input changed: ' + source['path'])


def _selected(data, component):
    items = [c for c in data['components'] if component is None or c['id'] == component]
    if not items:
        raise ScienceError('Unknown component')
    return items


def _completed(item):
    if not item['attempts'] or item['attempts'][-1]['status'] != 'completed':
        raise ScienceError('Complete component first: ' + item['id'])
    return item['attempts'][-1]


def _fresh(root, group, component):
    base = _confined(root, group + '/' + component)
    base.mkdir(parents=True, exist_ok=True)
    for i in range(1, 10001):
        path = base / f'v{i:03d}'
        if not path.exists() and not path.is_symlink():
            return path
    raise ScienceError('Too many artifact versions')


def _create(root, plan, dry_run=False):
    if not isinstance(plan, dict) or set(plan) - {'schema_version', 'title', 'components'} or (plan.get('schema_version') != 1 or isinstance(plan.get('schema_version'),bool)):
        raise ScienceError('Workflow plan requires schema_version=1, title and components')
    if not isinstance(plan.get('title'), str) or not plan['title'].strip():
        raise ScienceError('Workflow title is required')
    if not isinstance(plan.get('components'), list) or not 1 <= len(plan['components']) <= 10:
        raise ScienceError('Plan requires one to ten components in dependency order')
    if any((root / name).exists() or (root / name).is_symlink() for name in RESERVED):
        raise ScienceError('Workflow reserved paths must be fresh; existing evidence is preserved')
    components = []
    by_id = {}
    for raw in plan['components']:
        if not isinstance(raw, dict) or set(raw) - {'id', 'study_id', 'parameters', 'initial_state_from', 'acceptance'}:
            raise ScienceError('Invalid component fields')
        name = raw.get('id', '')
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,47}', name) or name in by_id:
            raise ScienceError('Component IDs must be unique simple names')
        sid = raw.get('study_id')
        params = resolve_parameters(sid, raw.get('parameters'))
        dependency = raw.get('initial_state_from')
        if dependency is not None:
            previous = by_id.get(dependency) if isinstance(dependency, str) else None
            if sid != 'organ-pacing' or not previous or previous['study_id'] != 'cell-pacing' or previous['parameters']['model'] != params['model'] or 'initial_state' in params:
                raise ScienceError('initial_state_from requires an earlier cell with the same model, and no initial_state parameter')
        sources = []
        if 'mesh_prefix' in params:
            prefix = Path(params['mesh_prefix']).expanduser()
            if not prefix.is_absolute():
                raise ScienceError('mesh_prefix must be absolute')
            params['mesh_prefix'] = str(prefix.resolve())
            sources.extend(fingerprint(prefix.with_suffix('.' + ext)) for ext in ('pts', 'elem', 'lon'))
        if 'initial_state' in params:
            path = Path(params['initial_state']).expanduser()
            if not path.is_absolute():
                raise ScienceError('initial_state must be absolute')
            from autocarp.analysis import parse_state_vector
            if parse_state_vector(path)[0] != params['model']:
                raise ScienceError('Initial state model differs from requested organ model')
            params['initial_state'] = str(path.resolve())
            sources.append(fingerprint(path))
        acceptance = raw.get('acceptance', {})
        if not isinstance(acceptance, dict) or set(acceptance) - {'speed_abs_tolerance_m_per_s'}:
            raise ScienceError('Only an explicit CV speed tolerance is supported')
        for key, value in acceptance.items():
            if sid != 'conduction-velocity' or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ScienceError('CV acceptance tolerance must be positive and finite')
        item = {'id': name, 'study_id': sid, 'requested_parameters': raw.get('parameters', {}), 'parameters': params,
                'initial_state_from': dependency, 'input_sources': sources, 'acceptance': acceptance,
                'attempts': [], 'analysis': [], 'replays': []}
        components.append(item)
        by_id[name] = item
    data = {'schema_version': 1, 'title': plan['title'], 'components': components, 'reports': [], 'verification_status': 'unverified'}
    data['plan_sha256'] = _plan_digest(data)
    if dry_run:return data
    for name in RESERVED[:7]:
        (root / name).mkdir()
    _save(root, data)
    return data


def _run(root, data, item, timeout_s, retry):
    from autocarp.studies import run_study
    attempts = item['attempts']
    if attempts and attempts[-1]['status'] == 'completed':
        return attempts[-1]
    if (root / 'snapshot.json').exists():
        raise ScienceError('Execution is frozen after the replay snapshot; create a new workflow for a new protocol')
    if attempts and (attempts[-1]['status'] == 'running' or not retry):
        raise ScienceError('Inspect/recover the interrupted attempt or explicitly retry a failed attempt; existing evidence is preserved')
    params = dict(item['parameters'])
    if item['initial_state_from']:
        parent = next(c for c in data['components'] if c['id'] == item['initial_state_from'])
        original = _confined(root, _completed(parent)['path'])
        receipt = json.loads((original / 'study-result.json').read_text())
        state = receipt['outputs'].get('state_vector')
        if not state:
            raise ScienceError('Cell did not produce an unambiguous saved state vector')
        params['initial_state'] = state['path']
    relative = f'original/{item["id"]}' if not attempts else f'attempts/{item["id"]}/attempt-{len(attempts) + 1:03d}'
    attempt = {'path': relative, 'status': 'running', 'resolved_parameters': params}
    attempts.append(attempt)
    _save(root, data)
    try:
        result = run_study(item['study_id'], _confined(root, relative), params, timeout_s)
        attempt.update(status='completed' if result['execution_status'] == 'succeeded' and result['result_contract']['evidence_complete'] else 'failed',
                       result_contract=result['result_contract'])
    except Exception as error:
        attempt.update(status='failed', error={'type': type(error).__name__, 'message': str(error)})
    path = _confined(root, relative)
    if path.exists():
        attempt['seal'] = seal(path)
    _save(root, data)
    return attempt


def _analyze(root, data, item):
    from autocarp.science_api import analyze_output
    attempt = _completed(item)
    if item['analysis'] and item['analysis'][-1]['status'] == 'completed':
        return item['analysis'][-1]
    source = _confined(root, attempt['path'])
    contract = json.loads((source / 'study-result.json').read_text())
    out = contract['outputs']
    analysis = _fresh(root, 'analysis', item['id'])
    figures = _fresh(root, 'figures', item['id'])
    analysis.mkdir(); figures.mkdir()
    record = {'path': str(analysis.relative_to(root)), 'figures': str(figures.relative_to(root)), 'status': 'running', 'artifacts': []}
    item['analysis'].append(record); _save(root, data)
    def measure(operation, source_path, name, options=None):
        value = analyze_output(operation, source_path, options or {})
        path = analysis / (name + '.json')
        write_json(path, value)
        record['artifacts'].append(str(path.relative_to(root)))
        return value
    def plot(operation, source_path, name, options=None):
        value = analyze_output(operation, source_path, {'output_prefix': str(figures / name), **(options or {})})
        record['artifacts'].extend(str(p.relative_to(root)) for p in sorted(figures.glob(name + '.*')))
        return value
    try:
        sid = item['study_id']
        if sid == 'cell-pacing':
            header = out['bench_header']['path']
            measure('cell-metrics', header, 'vm-metrics', {'bcl_ms': item['parameters']['bcl_ms']})
            plot('plot', header, 'vm')
            # Calcium is measured only when actually declared by the bench header.
            fields=[line.split()[0].removesuffix('.bin').split('.')[-1] for line in Path(header).read_text().splitlines()[1:] if len(line.split())>=4]
            if 'Cai' in fields:
                measure('cell-metrics',header,'cai-metrics',{'bcl_ms':item['parameters']['bcl_ms'],'quantity':'Cai'})
                plot('plot',header,'cai',{'quantity':'Cai'})
        elif sid == 'apd-restitution':
            table = out['restitution_table']['path']
            measure('restitution-summary', table, 'restitution')
            plot('plot-restitution', table, 'restitution')
        elif sid == 'conduction-velocity':
            table = out['cv_results']['path']
            value = measure('cv-summary', table, 'cv')
            target = item['parameters']['velocity_m_per_s']
            plot('plot-cv', table, 'cv', {'target_m_per_s': target})
            # Keep the requested target separate from the measured value.
            record['requested_speed_m_per_s'] = target
            record['acceptance_specification'] = item['acceptance']
            difference=abs(value.get('full_precision_speed_m_per_s',value['speed_m_per_s'])-target)
            tolerance=item['acceptance'].get('speed_abs_tolerance_m_per_s')
            record['measured_speed_m_per_s']=value['speed_m_per_s']
            record['absolute_target_difference_m_per_s']=difference
            record['acceptance_passed']=difference<=tolerance if tolerance is not None else None
            if record['acceptance_passed'] is False:
                raise ScienceError('Measured CV misses the explicit requested tolerance; protocol and target were preserved')
        else:
            vm = out['vm_igb']['path']
            measure('igb-info', vm, 'field-clock')
            activation = analyze_output('activation', vm, {'output': str(analysis / 'activation.json')})
            record['artifacts'].append(str((analysis / 'activation.json').relative_to(root)))
            record['activation_summary'] = activation
            plot('plot', vm, 'node-zero', {'node': 0})
            points = out.get('mesh_points')
            if not points:
                raise ScienceError('No unambiguous geometry for spatial figures')
            opts = {'points_path': points['path'], 'coordinate_unit': 'um'}
            plot('plot-activation', vm, 'activation', opts)
            plot('animate', vm, 'voltage', opts)
        record['status'] = 'completed'
    except Exception as error:
        record.update(status='failed', error={'type': type(error).__name__, 'message': str(error)})
    from autocarp.workflow_facts import analysis_summary
    summary_path=analysis/'summary.json'
    write_json(summary_path,analysis_summary(root,item,record,contract))
    record['artifacts'].append(str(summary_path.relative_to(root)))
    _check(root, data); _save(root, data)
    return record


def _replay(root, data, item, timeout_s, retry):
    from autocarp.studies import replay_study
    original = _confined(root, _completed(item)['path'])
    if item['replays'] and item['replays'][-1]['status'] == 'completed':
        return item['replays'][-1]
    if item['replays'] and item['replays'][-1]['status'] == 'running':
        previous = _confined(root,item['replays'][-1]['path'])
        manifest_path = previous / 'study.json'
        manifest = json.loads(manifest_path.read_text()) if manifest_path.is_file() else {}
        pid = manifest.get('execution_process',{}).get('pid')
        if not isinstance(pid,int) or pid < 2:
            raise ScienceError('Interrupted replay has no process identity; inspect it before retrying')
        try:
            os.killpg(pid,0)
        except ProcessLookupError:
            pass
        else:
            raise ScienceError('Previous replay process still exists; wait before requesting a fresh retry')
    if item['replays'] and not retry:
        raise ScienceError('Replay was interrupted or failed; explicit retry uses a fresh directory')
    if any(not c['attempts'] or c['attempts'][-1]['status'] == 'running' for c in data['components']):
        raise ScienceError('Finish all component executions before freezing the original snapshot')
    if not (root / 'snapshot.json').exists():
        write_json(root / 'snapshot.json', hashes(root / 'original'))
    destination = _fresh(root, 'replay', item['id'])
    record = {'path': str(destination.relative_to(root)), 'status': 'running'}
    item['replays'].append(record); _save(root, data)
    try:
        result = replay_study(original, destination, timeout_s)
        left = json.loads((original / 'study-result.json').read_text())['outputs']
        right = json.loads((destination / 'study-result.json').read_text())['outputs']
        keys = [key for key in ('vm_igb', 'state_vector', 'restitution_table', 'cv_results') if left.get(key)]
        comparisons = {key: bool(right.get(key) and left[key]['sha256'] == right[key]['sha256']) for key in keys}
        # Bench header names/content can embed directories; compare actual binary fields instead.
        if item['study_id'] == 'cell-pacing':
            from autocarp.science import bench_field_fingerprints
            a=bench_field_fingerprints(left['bench_header']['path']);b=bench_field_fingerprints(right['bench_header']['path'])
            comparisons['bench_fields']=set(a)==set(b) and all(a[k]['sha256']==b[k]['sha256'] and a[k]['width']==b[k]['width'] and a[k]['count']==b[k]['count'] for k in a)
            comparisons['Vm']=bool('Vm' in b and a['Vm']['sha256']==b['Vm']['sha256'])
        record.update(status='completed' if result['execution_status'] == 'succeeded' and result['original_preserved'] and comparisons and all(comparisons.values()) else 'failed',
                      numerical_equality=comparisons, original_preserved=result['original_preserved'], scientific_verification='not_performed')
        write_json(destination / 'managed-replay.json', record)
        record['seal'] = seal(destination)
    except Exception as error:
        record.update(status='failed', error={'type': type(error).__name__, 'message': str(error)})
    _check(root, data); _save(root, data)
    return record


def _context(root, data):
    artifacts = []; claims = []
    def add(relative, role, name):
        aid = re.sub('[^A-Za-z0-9_-]', '-', name)
        if any(a['id'] == aid for a in artifacts):
            aid += '-' + str(len(artifacts))
        artifacts.append({'id': aid, 'label': name, 'path': relative, 'role': role})
        return aid
    for item in data['components']:
        if not item['attempts']:
            continue
        attempt = item['attempts'][-1]
        path = attempt['path']
        if (root / path / 'study.json').is_file():
            add(path + '/study.json', 'run-manifest', item['id'] + '-run')
        if (root / path / 'study-result.json').is_file():
            add(path + '/study-result.json', 'source', item['id'] + '-outputs')
        for analysis in item['analysis'][-1:]:
            for relative in analysis.get('artifacts', []):
                suffix = Path(relative).suffix
                if suffix not in ('.png', '.gif', '.json', '.csv', '.pdf'):
                    continue
                role = 'figure' if suffix == '.png' else 'animation' if suffix == '.gif' else 'measurement' if suffix == '.json' and relative.startswith('analysis/') else 'source'
                aid = add(relative, role, item['id'] + '-' + Path(relative).stem + '-' + suffix[1:])
                if suffix == '.json' and relative.endswith('vm-metrics.json'):
                    value = json.loads((root / relative).read_text())
                    for key, unit in (('peak', 'mV'), ('apd90_ms', 'ms')):
                        if value.get('last_beat', {}).get(key) is not None:
                            claims.append({'label': item['id'] + ' last beat ' + key, 'value': value['last_beat'][key], 'unit': unit, 'source_id': aid, 'pointer': '/last_beat/' + key})
                if role == 'measurement' and relative.endswith('/summary.json'):
                    value=json.loads((root/relative).read_text())
                    for key,observed in value['metrics'].items():
                        claims.append({'label':item['id']+' '+key.replace('_',' '),'value':observed,'unit':value['units'][key],'source_id':aid,'pointer':'/metrics/'+key})
                if role == 'measurement' and relative.endswith('/activation.json'):
                    value=json.loads((root/relative).read_text())
                    for key,unit in (('activated_nodes','nodes'),('unactivated_nodes','nodes'),('first_activation_ms','ms'),('last_activation_ms','ms')):
                        if key in value:
                            claims.append({'label':item['id']+' '+key.replace('_',' '),'value':value[key],'unit':unit,'source_id':aid,'pointer':'/'+key})
                if role == 'measurement' and relative.endswith('/cv.json'):
                    value = json.loads((root / relative).read_text())
                    claims.append({'label': item['id'] + ' measured cable CV', 'value': value['speed_m_per_s'], 'unit': 'm/s', 'source_id': aid, 'pointer': '/speed_m_per_s'})
        for replay in item['replays'][-1:]:
            relative = replay['path'] + '/managed-replay.json'
            if (root / relative).is_file():
                aid = add(relative, 'replay-evidence', item['id'] + '-replay')
                value = json.loads((root / relative).read_text())
                claims.append({'label': item['id'] + ' original preserved', 'value': value['original_preserved'], 'unit': 'boolean', 'source_id': aid, 'pointer': '/original_preserved'})
    from autocarp.workflow_jobs import _read
    job=_read(root)
    if job and job.get('aggregate_path'):
        relative=job['aggregate_path'];path=_confined(root,relative)
        if path.is_file():
            aid=add(relative,'replay-evidence','workflow-replay-summary');value=json.loads(path.read_text())
            for key in ('original_preserved','numerical_replay_equal'):
                claims.append({'label':key.replace('_',' '),'value':value[key],'unit':'boolean','source_id':aid,'pointer':'/'+key})
    study_type = 'organ' if any(c['study_id'] == 'organ-pacing' for c in data['components']) else 'tissue' if any(c['study_id'] in ('niederer', 'conduction-velocity') for c in data['components']) else 'cell'
    template = {'schema_version': 1, 'title': data['title'], 'study_type': study_type, 'summary': '',
                'methods': [], 'results': [], 'limitations': [], 'conclusions': [], 'artifacts': artifacts, 'claims': claims}
    return {'report_template': template, 'spec_location': str(root / 'report-spec.json'),
            'instructions': 'Inspect the measurements and figures. Write your own summary, methods, results, limitations and conclusions. Save the completed spec at spec_location. Numerical binding is not independent scientific verification.',
            'scientific_verification': 'not_performed'}


def manage_workflow(action, workspace, plan=None, component=None, spec_path=None, timeout_s=900, retry=False, narrative_path=None, wait_s=0, since_revision=None, budget_s=3600, export_options=None, delivery_options=None, narrative=None):
    if not isinstance(timeout_s,(int,float)) or isinstance(timeout_s,bool) or not math.isfinite(timeout_s) or not 0 < timeout_s <= 3600:
        raise ScienceError('Timeout must be in (0,3600] seconds')
    if action not in ACTIONS:
        raise ScienceError('Unknown workflow action')
    if narrative is not None:
        if action != 'report' or narrative_path is not None or spec_path is not None:
            raise ScienceError('Inline narrative is report-only; supply narrative, narrative_path or spec_path, not more than one')
        from autocarp.workflow_reports import validate_inline_narrative
        narrative = validate_inline_narrative(narrative)  # Before locks or filesystem writes.
    root = Path(workspace).expanduser()
    if not root.is_absolute() or root.is_symlink():
        raise ScienceError('Workflow requires an absolute non-symlink workspace')
    root = root.resolve()
    if action == 'status':
        return {'workspace': str(root), **_load(root)}
    from autocarp import workflow_jobs
    if action=='poll':return workflow_jobs.poll(root,wait_s,since_revision)
    if action=='advance' and workflow_jobs.active(root):return workflow_jobs.poll(root)
    if workflow_jobs.active(root) and action!='status':raise ScienceError('A background workflow job is active; use poll for compact progress')
    ensure_writable(root)
    with locked(root):
        if action == 'create':
            data = _create(root, plan)
            return {'workspace': str(root), **data}
        if action=='deliver' and not (root/'workflow.json').exists():
            from autocarp.workflow_finish import finish_recording_delivery
            return finish_recording_delivery(root,delivery_options)
        data = _load(root); _check(root, data)
        if action=='advance':
            if component is not None:raise ScienceError('advance executes the complete frozen plan; component selection is only supported by individual stages')
            return workflow_jobs.start(root,data,timeout_s,retry,budget_s)
        if action=='brief':
            from autocarp.workflow_facts import brief
            return brief(root,data)
        if action=='export':
            from autocarp.workflow_facts import brief
            from autocarp.workflow_export import export_evidence
            return export_evidence(root,brief(root,data),export_options)
        if action=='deliver':
            from autocarp.workflow_finish import finish_delivery
            return finish_delivery(root,data,delivery_options)
        if action == 'context':
            return _context(root, data)
        if action == 'report':
            from autocarp.report_preflight import check_report_spec
            from autocarp.reporting import build_report
            if any(not c['analysis'] or c['analysis'][-1]['status'] != 'completed' or not c['replays'] or c['replays'][-1]['status'] != 'completed' for c in data['components']):
                raise ScienceError('Complete all analyses and replays before report assembly')
            composition=None
            template = _context(root,data)['report_template'] if narrative is not None or narrative_path is not None else None
            if narrative is not None:
                from autocarp.workflow_reports import write_inline_narrative
                narrative_path = write_inline_narrative(root,narrative)
            if narrative_path is not None:
                if spec_path is not None:raise ScienceError('Supply narrative_path or spec_path, not both')
                from autocarp.workflow_reports import compose_narrative
                composition=compose_narrative(root,template,narrative_path)
                spec_path=composition['spec_path']
            spec = Path(spec_path).resolve() if spec_path else root / 'report-spec.json'
            if spec.parent != root:
                raise ScienceError('Managed report spec must be directly in the workspace')
            output = _fresh(root, 'reports', 'report')
            preflight = check_report_spec(spec, output)
            if not preflight['ready']:
                return {'status': 'needs_revision', 'preflight': preflight}
            result = build_report(spec, output)
            if composition:
                provenance=json.loads(Path(result['provenance']['path']).read_text())
                copied=next(a for a in provenance['artifacts'] if a['id']=='agent-narrative-source')
                if copied['sha256']!=composition['narrative_source']['sha256']:raise ScienceError('Narrative source changed before rendering; inspect preserved report artifacts')
                result['agent_narrative_source']=composition['narrative_source']
            data['reports'].append(result); _check(root, data); _save(root, data)
            return result
        result = []
        for item in _selected(data, component):
            if action == 'run':
                record = _run(root, data, item, timeout_s, retry)
            elif action == 'analyze':
                record = _analyze(root, data, item)
            elif action == 'replay':
                record = _replay(root, data, item, timeout_s, retry)
            elif action == 'recover':
                if not item['attempts'] or item['attempts'][-1]['status'] != 'running':
                    continue
                record = item['attempts'][-1]
                path = _confined(root, record['path'])
                manifest = json.loads((path / 'study.json').read_text()) if (path / 'study.json').is_file() else {}
                pid = manifest.get('execution_process', {}).get('pid')
                if not isinstance(pid, int) or pid < 2:
                    raise ScienceError('No process identity; inspect the private run and resolve manually before retrying')
                try:
                    os.killpg(pid, 0)
                except ProcessLookupError:
                    record.update(status='failed', recovery='Recorded process is gone; explicit retry will preserve this attempt')
                    record['seal'] = seal(path); _save(root, data)
                else:
                    raise ScienceError('Recorded simulation process still exists; no rerun or termination performed')
            else:
                raise ScienceError('Action is not implemented')
            result.append({'component': item['id'], **record})
            if record.get('status') == 'failed':
                break
        _check(root, data)
        return {'workspace': str(root), 'action': action, 'components': result, 'verification_status': 'unverified'}
