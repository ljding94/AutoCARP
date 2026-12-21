"""CA-19 bounded trace/reflection iteration on frozen, known CA-16 tasks.

This is a GEPA-inspired orchestration aid, not the GEPA algorithm. It never
generates/applies patches, feeds hidden answers to builders, or retries cases.
Private specs and raw traces remain private; status prints aggregate metadata.
"""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from evaluation.expanded.run import input_hashes, sha
from evaluation.ca09.benchmark import events as parse_events
from evaluation.multimodel.original import FROZEN_SUMMARY, frozen_grader_files, original_tasks
from evaluation.reliability.metrics import attempt, event_usage, group
from evaluation.reliability.cleanup import cleanup
from evaluation.remote.campaign import runtime_identity

SOURCE = Path(__file__).resolve().parents[2]
MODULE = 'evaluation.multimodel.iteration'
DIAGNOSTIC = {
    'ergo': ['slab-dt10', 'organ-150', 'replay-cell-700', 'workflow-cell'],
    'gemma31b': ['organ-150', 'replay-cell-700', 'workflow-cell', 'slab-dt10'],
}
SENTINELS = {'ergo': 'workflow-cell', 'gemma31b': 'slab-dt10'}
CONFIRMATION = ['cell-550', 'restitution-650', 'slab-dx400', 'organ-250',
                'trace-real-window', 'workflow-tissue']
MAX_CANDIDATES = 3
MAX_WALL_S = 6 * 3600


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def load(path):
    return json.loads(Path(path).read_text())


def save_new(path, value):
    """Append-only evidence: an existing record is never silently overwritten."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x') as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write('\n')


@contextmanager
def locked(root):
    with (Path(root) / '.lock').open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def select_tasks(tasks, ids):
    if not ids or len(ids) != len(set(ids)):
        raise ValueError('Declare distinct nonempty task IDs')
    selected = []
    for tid in ids:
        found = [task for task in tasks if task['id'] == tid]
        if len(found) != 1:
            raise ValueError('Missing or duplicate original task: ' + tid)
        selected.append(found[0])
    return selected


def all_tasks(summary_path):
    # original_tasks checks exact bytes, historical scores and evaluator identity.
    summary, _ = original_tasks(Path(summary_path).read_bytes(), 'breadth')
    return summary['protocol']['tasks']


def tree_seal(root):
    root = Path(root)
    return {str(path.relative_to(root)): sha(path) for path in sorted(root.rglob('*'))
            if path.is_file() and '__pycache__' not in path.parts}


def source_seal(source):
    source = Path(source).resolve()
    if subprocess.check_output(['git', 'status', '--porcelain'], cwd=source, text=True).strip():
        raise ValueError('Clean committed source checkout required')
    files = subprocess.check_output(['git', 'ls-files', 'src', 'evaluation', 'tests',
                                     '.agents', 'pyproject.toml', 'uv.lock'], cwd=source, text=True).splitlines()
    return {'commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=source, text=True).strip(),
            'files': {name: sha(source / name) for name in files}}


def evaluator_seal():
    return source_seal(SOURCE)


def model_seal(spec):
    profiles = spec['model_profiles']
    if len(profiles) != 2 or {p['key'] for p in profiles} != set(DIAGNOSTIC):
        raise ValueError('Exactly Ergo and Gemma31b profiles required')
    return {'common_sha256': digest(spec['common']), 'profiles_sha256': digest(profiles),
            'model_config_sha256': {p['key']: sha(p['config']) for p in profiles}}


def data_seal(tasks):
    return {'inputs': input_hashes(tasks),
            'references': {str(Path(t['references_root']) / name): sha(Path(t['references_root']) / name)
                           for t in tasks for name in ('expected.json', 'provenance.json')}}


def init(root, spec_path, summary_path):
    tasks = all_tasks(summary_path)
    selected = select_tasks(tasks, list(dict.fromkeys(sum(DIAGNOSTIC.values(), []) + CONFIRMATION)))
    if set(CONFIRMATION) & set(sum(DIAGNOSTIC.values(), [])):
        raise ValueError('Confirmation and diagnostic tasks must be disjoint')
    plan = {'schema_version': 1, 'work_item': 'CA-19', 'method': 'Bounded GEPA-inspired closed-trace reflection; not full GEPA',
            'scope': 'Known benchmark development; reserved known variants are not unseen or held out',
            'summary_path': str(Path(summary_path).resolve()), 'summary_sha256': FROZEN_SUMMARY,
            'diagnostic': DIAGNOSTIC, 'sentinels': SENTINELS, 'confirmation': CONFIRMATION,
            'max_candidates': MAX_CANDIDATES, 'max_wall_s': MAX_WALL_S, 'max_attempts': 36,
            'diagnostic_required_passes': 7, 'confirmation_candidates': 1,
            'evaluator': evaluator_seal(), 'graders': frozen_grader_files(SOURCE),
            'models': model_seal(load(spec_path)), 'data': data_seal(selected),
            'task_sha256': {t['id']: digest(t) for t in selected},
            'prompt_sha256': {t['id']: hashlib.sha256(t['prompt'].encode()).hexdigest() for t in selected},
            'seconds': {t['id']: t['seconds'] for t in selected},
            'tools': 120, 'repeated_calls': 8, 'trials': 1,
            'automatic_patch_application': False, 'automatic_retries': False,
            'manual_actor_help': False, 'automatic_mass_expansion': False,
            'pricing': None, 'comparative_efficacy_claim': False}
    root = Path(root)
    root.mkdir(parents=True, exist_ok=False)
    save_new(root / 'plan.json', plan)
    save_new(root / 'plan-seal.json', {'sha256': sha(root / 'plan.json')})
    return plan


def checked_plan(root):
    root = Path(root)
    if sha(root / 'plan.json') != load(root / 'plan-seal.json')['sha256']:
        raise ValueError('Campaign plan changed')
    plan = load(root / 'plan.json')
    if evaluator_seal() != plan['evaluator'] or frozen_grader_files(SOURCE) != plan['graders']:
        raise ValueError('Evaluator source changed')
    tasks = select_tasks(all_tasks(plan['summary_path']), list(plan['task_sha256']))
    if {t['id']: digest(t) for t in tasks} != plan['task_sha256'] or data_seal(tasks) != plan['data']:
        raise ValueError('Frozen descriptor/input/reference data changed')
    return plan, tasks


def candidate_source(candidate):
    source = candidate.get('source_checkout')
    if source is None:
        skills = Path(candidate['skill_source']).resolve()
        if skills.name != '.agents':
            raise ValueError('Declare candidate source_checkout when skill_source is not its .agents directory')
        source = skills.parent
    return Path(source).resolve()


def candidate_seal(spec):
    candidate = spec['variants']['revised_plugin']
    source = candidate_source(candidate)
    sources = source_seal(source)
    commit = subprocess.check_output(['git', 'rev-parse', candidate['source_commit']], cwd=source, text=True).strip()
    if sources['commit'] != commit:
        raise ValueError('Candidate source checkout HEAD differs from source_commit')
    runtime = runtime_identity({'mcp_server': {'command': candidate['command']},
                                'wheel': candidate['wheel'], 'source_commit': candidate['source_commit']}, source)
    return {'candidate_commit': candidate['source_commit'], 'wheel_sha256': sha(candidate['wheel']),
            'command_sha256': sha(candidate['command']), 'skill_files': tree_seal(Path(candidate['skill_source']) / 'skills'),
            'source_checkout': str(source), 'source_seal': sources, 'installed_runtime': runtime}


def register(root, spec_path, core_gate, delivery_gate):
    root = Path(root)
    with locked(root):
        plan, _ = checked_plan(root)
        spec = load(spec_path)
        if model_seal(spec) != plan['models']:
            raise ValueError('Model settings/environment differ from campaign freeze')
        candidates = sorted((root / 'candidates').glob('*/candidate.json'))
        if len(candidates) >= plan['max_candidates'] or (root / 'confirmation-choice.json').exists():
            raise ValueError('Candidate pool closed or full')
        if candidates and not (candidates[-1].parent / 'reflection.json').exists():
            raise ValueError('Close and reflect on the previous diagnostic before registering another candidate')
        seal = candidate_seal(spec)
        if any(load(path)['seal']['candidate_commit'] == seal['candidate_commit'] for path in candidates):
            raise ValueError('Candidate already registered; no fresh retry slot')
        for path in (core_gate, delivery_gate):
            gate = load(path)
            if gate.get('passed') is not True or any(gate.get(k) != seal[k] for k in ('candidate_commit', 'wheel_sha256')):
                raise ValueError('Real core and original delivery gates must bind exact candidate/wheel')
        number = '%02d' % (len(candidates) + 1)
        record = {'id': number, 'seal': seal, 'spec_path': str(Path(spec_path).resolve()),
                  'spec_sha256': sha(spec_path), 'gates': {str(Path(p).resolve()): sha(p) for p in (core_gate, delivery_gate)}}
        save_new(root / 'candidates' / number / 'candidate.json', record)
        save_new(root / 'candidates' / number / 'candidate-seal.json',
                 {'sha256': sha(root / 'candidates' / number / 'candidate.json')})
        return {'registered': number, 'candidate_commit': seal['candidate_commit']}


def checked_candidate(root, candidate, plan):
    if candidate not in ('01', '02', '03'):
        raise ValueError('Use a registered candidate ID: 01, 02 or 03')
    folder = Path(root) / 'candidates' / candidate
    if sha(folder / 'candidate.json') != load(folder / 'candidate-seal.json')['sha256']:
        raise ValueError('Immutable candidate record changed')
    record = load(folder / 'candidate.json')
    spec = load(record['spec_path'])
    if sha(record['spec_path']) != record['spec_sha256'] or candidate_seal(spec) != record['seal']:
        raise ValueError('Immutable candidate/spec/skills changed')
    if model_seal(spec) != plan['models'] or any(sha(path) != value for path, value in record['gates'].items()):
        raise ValueError('Models or gate receipts changed')
    return record, spec


def outcomes(root, candidate, phase):
    base = Path(root) / 'candidates' / candidate / phase
    return [load(path) for path in sorted(base.glob('*/*/result.json'))]


def diagnostic_gate(records):
    keys = {(r['model'], r['task_id']) for r in records}
    expected = {(model, tid) for model, ids in DIAGNOSTIC.items() for tid in ids}
    return (len(records) == 8 and keys == expected and sum(r.get('passed') is True for r in records) >= 7
            and all(any(r['model'] == m and r['task_id'] == tid and r.get('passed') is True for r in records)
                    for m, tid in SENTINELS.items())
            and all(r.get('cleanup_passed') is True and r.get('inputs_unchanged') is True
                    and not r.get('interrupted') for r in records))


def reflect(root, candidate, path):
    """Store a manager-reviewed hypothesis/evidence receipt, never executable code."""
    root = Path(root)
    with locked(root):
        plan, _ = checked_plan(root)
        checked_candidate(root, candidate, plan)
        records = outcomes(root, candidate, 'diagnostic')
        if len(records) != 8:
            raise ValueError('All eight diagnostic attempts must close before reflection')
        value = load(path)
        if (value.get('manager_reviewed') is not True or value.get('no_hidden_answers') is not True
                or value.get('automatic_patch_application') is not False
                or not isinstance(value.get('builder_resources'), list)
                or not all(isinstance(value.get(k), str) and value[k].strip()
                           for k in ('hypothesis', 'trace_evidence', 'proposed_scope', 'cost_accounting'))):
            raise ValueError('Reflection needs reviewed hypothesis, trace evidence, scope and builder-cost accounting')
        for resource in value['builder_resources']:
            if (not isinstance(resource, dict) or not resource.get('model')
                    or not {'duration_s', 'tool_calls', 'usage', 'usage_coverage', 'evidence_sha256'} <= resource.keys()):
                raise ValueError('Builder resources need model, duration/tools, token/cache usage, coverage and evidence hash; unknowns are null')
        save_new(root / 'candidates' / candidate / 'reflection.json',
                 {'reflection': value, 'source_sha256': sha(path),
                  'diagnostic_results_sha256': digest(records), 'diagnostic_gate_passed': diagnostic_gate(records)})


def remaining(root, plan, now=None):
    start = Path(root) / 'started.json'
    if not start.exists():
        return plan['max_wall_s']
    receipt = load(start)
    wall = receipt['deadline_unix'] - (time.time() if now is None else now)
    # Monotonic time survives process restarts on the same boot. UTC remains the
    # conservative fallback across reboot; pauses never replenish the allowance.
    boot = Path('/proc/sys/kernel/random/boot_id')
    if now is None and boot.exists() and receipt.get('boot_id') == boot.read_text().strip():
        wall = min(wall, plan['max_wall_s'] - (time.monotonic() - receipt['started_monotonic']))
    return max(0, wall)


def run_process(command, path, timeout):
    """One process group, hard outer ceiling, graceful stop only between cases."""
    started = time.monotonic()
    def interrupt(signum, frame):
        raise InterruptedError('Driver received termination signal ' + str(signum))
    previous = {sig: signal.signal(sig, interrupt) for sig in (signal.SIGTERM, signal.SIGHUP)}
    process = None
    try:
        with Path(path).open('xb') as log:
            process = subprocess.Popen(command, cwd=SOURCE, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                while process.poll() is None:
                    if time.monotonic() - started >= timeout:
                        raise TimeoutError('Campaign outer deadline')
                    time.sleep(.2)
                return process.returncode
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def collect_attempt(folder, model, tid, interrupted=False):
    folder = Path(folder)
    summary = folder / 'cohort' / 'summary.json'
    cases = load(summary).get('cases', []) if summary.exists() else []
    if cases:
        case = cases[0]
        return {**case, 'model': model, 'cleanup_passed': case.get('execution_integrity', {}).get('cleanup_passed') is True,
                'inputs_unchanged': case.get('checks', {}).get('inputs_unchanged') is True,
                'interrupted': interrupted, 'primary_passed': case.get('passed') is True,
                'cohort_summary_sha256': sha(summary)}
    events = list((folder / 'cohort').rglob('events.jsonl')) if (folder / 'cohort').exists() else []
    usage = event_usage(events[0]) if len(events) == 1 else {}
    calls = len(parse_events('pi', events[0])[0]) if len(events) == 1 else None
    artifacts = [p for p in folder.rglob('*') if p.is_file()]
    last_observed = max((p.stat().st_mtime for p in artifacts), default=time.time())
    # Partial usage is retained with explicit missing completion/cleanup coverage.
    return {'model': model, 'task_id': tid, 'arm': 'revised_plugin', 'trial': 1, 'family': 'unknown',
            'passed': False, 'failure_class': 'interrupted_or_infrastructure_blocked',
            'duration_s': None, 'observed_active_span_s': max(0, last_observed - load(folder / 'started.json')['started_unix']),
            'tool_calls': calls, 'model_calls': usage.get('coverage', {}).get('started_model_messages'),
            'usage': {**usage.get('tokens', {}), 'reasoning': usage.get('reasoning_tokens')},
            'usage_coverage': {**usage.get('coverage', {}), 'complete': False},
            'events_sha256': usage.get('events_sha256'), 'cleanup_passed': False, 'inputs_unchanged': False,
            'interrupted': True, 'case_path': str(folder), 'partial_resource_observations': True}


def emergency_cleanup(folder, target=None):
    """Workers/actors can create new sessions; kill only case-owned Linux PIDs."""
    folder = Path(folder)
    cohort = folder / 'cohort' if target is None else Path(target)
    if not cohort.exists():
        receipt = {'passed': True, 'scope': 'No cohort directory was created; no actor preparation occurred'}
    else:
        try:
            receipt = cleanup(cohort.resolve())
        except Exception as error:
            receipt = {'passed': False, 'error_type': type(error).__name__, 'scope': 'Case-scoped emergency cleanup failed; independent review required'}
    save_new(folder / ('emergency-cleanup-' + str(time.time_ns()) + '.json'), receipt)
    return receipt


def worker(root, candidate, phase, model=None, tid=None):
    plan, tasks = checked_plan(root)
    record, private = checked_candidate(root, candidate, plan)
    selected = private['variants']['revised_plugin']
    if model is None:
        source = candidate_source(selected)
        env = os.environ | private['common']['mcp_server']['env']
        env['PATH'] = str(Path(selected['command']).parent) + ':' + ':'.join(private['common']['host_bin_dirs']) + ':' + env.get('PATH', '/usr/bin:/bin')
        env.update(PYTHONPATH=str(source / 'src'), AUTOCARP_INTEGRATION='1', AUTOCARP_MCP_INTEGRATION='1',
                   AUTOCARP_MCP_COMMAND=selected['command'] + ' -m autocarp.mcp_server',
                   AUTOCARP_MCP_CWD=str(source), AUTOCARP_CLI_CWD=str(source),
                   AUTOCARP_CA05_EVIDENCE_DIR=str(Path(root) / 'candidates' / candidate / 'integration-evidence'))
        env['TMPDIR'] = str(Path(root) / 'candidates' / candidate / 'suite-temporary')
        return subprocess.call([selected['command'], '-m', 'unittest', 'discover', '-s', 'tests', '-v'], cwd=source, env=env)
    from evaluation.multimodel.run import run
    profile = next(p for p in private['model_profiles'] if p['key'] == model)
    spec = json.loads(json.dumps(private['common']))
    spec.update(source_commit=selected['source_commit'], wheel=selected['wheel'], skill_source=selected['skill_source'])
    spec['mcp_server']['command'] = selected['command']
    spec['pi']['models'] = profile['config']
    spec['model_selection'] = profile['selection']
    folder = Path(root) / 'candidates' / candidate / phase / model / tid
    run(folder / 'cohort', {'revised_plugin': spec}, select_tasks(tasks, [tid]), FROZEN_SUMMARY,
        arms=('revised_plugin',), availability_budget_s=60, task_protocol='ca16')
    return 0


def execute(root, candidate, phase, release_path):
    root = Path(root).resolve()
    with locked(root):
        plan, _ = checked_plan(root)
        record, _ = checked_candidate(root, candidate, plan)
        release = load(release_path)
        if (release.get('helper_inference_finished') is not True or release.get('candidate_frozen') is not True
                or release.get('candidate_commit') != record['seal']['candidate_commit']):
            raise ValueError('Explicit helpers-finished/candidate-frozen release must bind candidate')
        if (root / 'STOP').exists():
            raise ValueError('Stop requested; use resume after reviewing saved status')
        started = root / 'started.json'
        if not started.exists():
            boot = Path('/proc/sys/kernel/random/boot_id')
            save_new(started, {'started_unix': time.time(), 'deadline_unix': time.time() + plan['max_wall_s'],
                               'started_monotonic': time.monotonic(), 'boot_id': boot.read_text().strip() if boot.exists() else None})
        candidate_root = root / 'candidates' / candidate
        if phase == 'confirmation':
            if not diagnostic_gate(outcomes(root, candidate, 'diagnostic')) or not (candidate_root / 'reflection.json').exists():
                raise ValueError('Confirmation requires reviewed complete diagnostic >=7/8 and both sentinels')
            choice = root / 'confirmation-choice.json'
            if not choice.exists():
                save_new(choice, {'candidate': candidate, 'candidate_commit': record['seal']['candidate_commit']})
            if load(choice)['candidate'] != candidate:
                raise ValueError('Only one frozen winner may use reserved confirmation tasks')
        suite = candidate_root / 'required-suite.json'
        if not suite.exists():
            if (candidate_root / 'required-suite.log').exists():
                raise ValueError('Interrupted/failed required suite retained; no automatic retry')
            if remaining(root, plan) < 660:
                return {'state': 'wall_budget_exhausted', 'incomplete': True}
            temporary = candidate_root / 'suite-temporary'
            temporary.mkdir(exist_ok=False)
            code = None
            try:
                code = run_process([sys.executable, '-m', MODULE, '_worker', '--root', str(root), '--candidate', candidate, '--phase', phase],
                                   candidate_root / 'required-suite.log', min(600, remaining(root, plan)))
            finally:
                clean = emergency_cleanup(candidate_root, temporary)
                save_new(suite, {'passed': code == 0 and clean['passed'] and not clean.get('case_processes_alive_at_agent_exit', False),
                                 'exit_code': code, 'cleanup': clean, 'log_sha256': sha(candidate_root / 'required-suite.log')})
        if load(suite).get('passed') is not True:
            raise ValueError('Required suite failed; no actor launched')
        panel = plan['diagnostic'] if phase == 'diagnostic' else {m: plan['confirmation'] for m in DIAGNOSTIC}
        for model, ids in panel.items():
            for tid in ids:
                folder = candidate_root / phase / model / tid
                result_path = folder / 'result.json'
                if result_path.exists():
                    result = load(result_path)
                    if (result.get('interrupted') or not result.get('cleanup_passed')
                            or result.get('outer_cleanup', {}).get('passed') is False) and not (folder / 'cleanup-resolution.json').exists():
                        raise ValueError('Prior interruption/cleanup failure needs an explicit cleanup receipt')
                    continue
                if (folder / 'started.json').exists():
                    emergency_cleanup(folder)
                    save_new(result_path, collect_attempt(folder, model, tid, interrupted=True))
                    raise ValueError('Recovered interrupted attempt; it will never be retried; cleanup review required')
                checked_plan(root)
                checked_candidate(root, candidate, plan)
                if (root / 'STOP').exists():
                    return {'state': 'stopped_between_attempts', 'incomplete': True}
                # Preserve original task limits. Do not shorten an attempt to fill a slot.
                if remaining(root, plan) < plan['seconds'][tid] + 180:
                    return {'state': 'wall_budget_exhausted', 'incomplete': True}
                folder.mkdir(parents=True, exist_ok=False)
                save_new(folder / 'started.json', {'started_unix': time.time(), 'release_sha256': sha(release_path)})
                interrupted = True
                try:
                    code = run_process([sys.executable, '-m', MODULE, '_worker', '--root', str(root), '--candidate', candidate,
                                        '--phase', phase, '--model', model, '--task', tid],
                                       folder / 'worker.log', remaining(root, plan))
                    interrupted = code != 0
                finally:
                    outer_cleanup = emergency_cleanup(folder) if interrupted else None
                    result = collect_attempt(folder, model, tid, interrupted)
                    if outer_cleanup is not None:
                        result['outer_cleanup'] = outer_cleanup
                    save_new(result_path, result)
                if interrupted or not result['cleanup_passed'] or not result['inputs_unchanged']:
                    raise ValueError('Attempt infrastructure/integrity block; preserve partial records and review before resuming')
        return {'state': phase + '_complete', 'candidate': candidate,
                'diagnostic_gate_passed': diagnostic_gate(outcomes(root, candidate, 'diagnostic'))}


def status(root):
    root = Path(root)
    plan = load(root / 'plan.json')
    result = {'scope': plan['scope'], 'remaining_wall_s': remaining(root, plan), 'stop_requested': (root / 'STOP').exists(),
              'pricing': None, 'candidates': {}, 'comparative_efficacy_claim': False}
    for path in sorted((root / 'candidates').glob('*/candidate.json')):
        candidate = path.parent.name
        result['candidates'][candidate] = {'candidate_commit': load(path)['seal']['candidate_commit'], 'phases': {}}
        for phase in ('diagnostic', 'confirmation'):
            records = outcomes(root, candidate, phase)
            result['candidates'][candidate]['phases'][phase] = {
                model: group([attempt({**r, 'passed': r.get('passed') is True and not r.get('interrupted')
                                       and r.get('inputs_unchanged') is True and r.get('cleanup_passed') is True,
                                       'failure_class': 'interrupted_or_integrity_blocked' if r.get('interrupted') or not r.get('inputs_unchanged') or not r.get('cleanup_passed') else r.get('failure_class')})
                              for r in records if r['model'] == model]) for model in DIAGNOSTIC}
            result['candidates'][candidate]['phases'][phase]['verdict_basis'] = 'Orchestration acceptance requires primary pass plus complete worker/input/cleanup integrity; immutable primary verdict retained in each result/cohort summary'
        result['candidates'][candidate]['diagnostic_gate_passed'] = diagnostic_gate(outcomes(root, candidate, 'diagnostic'))
        reflection = path.parent / 'reflection.json'
        result['candidates'][candidate]['builder_resources'] = load(reflection)['reflection']['builder_resources'] if reflection.exists() else None
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('init', 'register', 'run', 'reflect', 'status', 'stop', 'resume', 'resolve-cleanup', '_worker'))
    parser.add_argument('--root', required=True)
    for name in ('spec', 'source-summary', 'core-gate', 'delivery-gate', 'candidate', 'release', 'reflection', 'model', 'task', 'receipt'):
        parser.add_argument('--' + name)
    parser.add_argument('--phase', choices=('diagnostic', 'confirmation'), default='diagnostic')
    args = parser.parse_args()
    required = {'init': ('spec', 'source_summary'), 'register': ('spec', 'core_gate', 'delivery_gate'),
                'run': ('candidate', 'release'), 'reflect': ('candidate', 'reflection'),
                'resolve-cleanup': ('candidate', 'model', 'task', 'receipt'), '_worker': ('candidate',)}
    for name in required.get(args.action, ()):
        if not getattr(args, name):
            parser.error('--' + name.replace('_', '-') + ' required for ' + args.action)
    root = Path(args.root).resolve()
    if args.action == 'init':
        value = init(root, args.spec, args.source_summary)
        value = {'state': 'planned', 'max_candidates': value['max_candidates'], 'max_attempts': value['max_attempts']}
    elif args.action == 'register':
        value = register(root, args.spec, args.core_gate, args.delivery_gate)
    elif args.action == 'run':
        value = execute(root, args.candidate, args.phase, args.release)
    elif args.action == 'reflect':
        reflect(root, args.candidate, args.reflection)
        value = {'state': 'reflection_recorded'}
    elif args.action == '_worker':
        raise SystemExit(worker(root, args.candidate, args.phase, args.model, args.task))
    elif args.action == 'stop':
        if not (root / 'STOP').exists():
            save_new(root / 'STOP', {'requested_unix': time.time(), 'scope': 'Finish current attempt, then stop'})
        value = {'state': 'stop_requested_between_attempts'}
    elif args.action == 'resume':
        with locked(root):
            if (root / 'STOP').exists():
                history = root / 'stop-history'
                history.mkdir(exist_ok=True)
                (root / 'STOP').rename(history / (str(time.time_ns()) + '.json'))
        value = {'state': 'ready_to_resume', 'deadline_extended': False}
    elif args.action == 'resolve-cleanup':
        with locked(root):
            plan, _ = checked_plan(root)
            checked_candidate(root, args.candidate, plan)
            if args.model not in DIAGNOSTIC or args.task not in plan['task_sha256']:
                raise ValueError('Unknown model/task')
            folder = root / 'candidates' / args.candidate / args.phase / args.model / args.task
            receipt = load(args.receipt)
            if (receipt.get('passed') is not True or receipt.get('case_processes_alive_at_agent_exit') is not False
                    or receipt.get('attempt_path') != str(folder.resolve()) or not receipt.get('evidence')):
                raise ValueError('Cleanup receipt needs exact attempt path, evidence and no live case processes')
            save_new(folder / 'cleanup-resolution.json', {'receipt': receipt, 'source_sha256': sha(args.receipt)})
        value = {'state': 'cleanup_review_recorded', 'original_outcome_unchanged': True}
    else:
        value = status(root)
    print(json.dumps(value, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
