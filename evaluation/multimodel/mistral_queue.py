"""One-use CA-19 handoff from the GPT-OSS run to the same frozen Mistral study."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time

BASE = Path('/home/ldq/Work/AutoCARP')
SOURCE = BASE / 'campaigns/ca19-swarm-evaluator1'
RUNS = BASE / 'runs'
OLD = RUNS / 'ca19-fleet-full.1'
NEW = RUNS / 'ca19-mistral-full.1'
JOB = RUNS / 'ca19-mistral-full-job.1'
QUEUE = RUNS / 'ca19-mistral-next.1'
HERE = Path(__file__).resolve().parent
FROZEN = 'a9410d7bde87faf64c80efb0afb46cdd07a983ced4529b5d124d36e8693bc0ac'
MODEL = 'mistral-local/mistral-5-flash'
FILES = {
    'models.json': '1bd26db8b389d21554f7572788dc1e854684bf43608b0e223ffc5301e00d14ad',
    'selection.json': '35f60bc63f324471177ad17b99df9b8148e62afa2ac21d9fec05534a4d428727',
    'full_fleet.py': '48c2637ef95023ebf67710bfdfe5039cc24ba993ea2dd140362df577d11a2b26',
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def status(state, **details):
    tmp = QUEUE / 'status.tmp'
    tmp.write_text(json.dumps(dict(state=state, updated_unix=time.time(), **details), indent=2))
    tmp.replace(QUEUE / 'status.json')


def guard():
    require(not (QUEUE / 'STOP').exists(), 'Queue cancelled')
    require(sha(OLD / 'plan.json') == FROZEN, 'Unexpected predecessor')
    require(all(sha(HERE / name) == digest for name, digest in FILES.items()), 'Payload changed')
    require(not JOB.exists(), 'Never reuse a job')


def check_baseline(plan, receipt, rows, summary_hash):
    require(receipt == dict(plan_sha256=FROZEN, attempts=108, summary_sha256=summary_hash),
            'Missing or inconsistent completion receipt')
    slots = [(c['task_id'], c['trial'], c['arm']) for c in rows]
    require(len(slots) == len(set(slots)) == 108 and
            hashlib.sha256(json.dumps(slots, sort_keys=True).encode()).hexdigest()
            == plan['schedule_sha256'], 'Incomplete predecessor schedule')
    require(all(c['model'] == plan['model'] and c['checks']['inputs_unchanged']
                and c['checks']['valid_timing'] and c['execution_integrity']['cleanup_passed']
                for c in rows), 'Predecessor integrity failed')


def compare_plans(old, new):
    expected = dict(old, model=MODEL, model_sha256=FILES['models.json'],
                    runner_sha256=FILES['full_fleet.py'])
    require(new == expected, 'Benchmark changed beyond model and runner identity')


def wait_for_baseline():
    from evaluation.ca09.process import processes
    status('waiting_for_gpt_oss')
    while True:
        guard()
        job = load(RUNS / 'ca19-fleet-full-job.1/status.json')
        live = processes().get(job['pid'])
        same = live and live[1] == job['birth']
        if job['state'] == 'succeeded' and not same:
            require(job['exit_code'] == 0 and job['stop_reason'] == 'process_exit',
                    'Predecessor exit failed')
            break
        require(same and job['state'] in ('running', 'succeeded'), 'Predecessor stopped')
        time.sleep(60)
    summary = OLD / 'cohort/summary.json'
    check_baseline(load(OLD / 'plan.json'), load(OLD / 'complete.json'),
                   load(summary)['cases'], sha(summary))


def probe(common):
    from evaluation.ca09.benchmark import events
    folder = QUEUE / 'pi-check'
    folder.mkdir()
    cfg = folder / 'config'
    cfg.mkdir()
    shutil.copyfile(HERE / 'models.json', cfg / 'models.json')
    token = secrets.token_hex(8)
    (folder / 'probe.txt').write_text('receipt=' + token)
    env = dict(HOME=str(folder), PI_OFFLINE='1', PI_CODING_AGENT_DIR=str(cfg),
               PATH=':'.join(common['host_bin_dirs']) + ':/usr/bin:/bin')
    cmd = [common['pi']['binary'], '--model', MODEL, '--thinking', 'off', '--no-session',
           '--mode', 'json', '--print', '--no-context-files', '--no-prompt-templates',
           '--no-themes', '--no-skills', '--no-extensions', '--no-mcp', '--tools', 'read',
           'Use read on probe.txt in the current directory and return only the receipt value.']
    path = folder / 'events.jsonl'
    with path.open('xb') as out, (folder / 'stderr.log').open('xb') as err:
        subprocess.run(cmd, env=env, cwd=folder, stdout=out, stderr=err, timeout=180, check=True)
    calls, _, parsed = events('pi', path)
    require(any(c['name'] == 'read' for c in calls) and parsed['completed']
            and token in parsed['final_message'], 'Pi tool-use probe failed')


def diagnostics(spec):
    from evaluation.multimodel.development import FROZEN_CA18, development_tasks, feature_call_observed
    from evaluation.multimodel.run import run
    from evaluation.multimodel.models import selection
    source = RUNS / 'ca18-campaign.2/primary/summary.json'
    require(sha(source) == FROZEN_CA18, 'Development source changed')
    tasks = development_tasks(load(source)['protocol']['tasks'])
    candidate = spec['variants']['revised_plugin']
    rows = []
    for key in ('mistral5flash', 'gemma31b'):
        guard()
        status('development_checks', model=key, completed=len(rows))
        profile = (dict(config=str(HERE / 'models.json'), selection=load(HERE / 'selection.json'))
                   if key == 'mistral5flash' else
                   next(p for p in spec['model_profiles'] if p['key'] == key))
        common = deepcopy(spec['common'])
        common.update(source_commit=candidate['source_commit'], wheel=candidate['wheel'],
                      skill_source=candidate['skill_source'], model_selection=profile['selection'])
        common['mcp_server']['command'] = candidate['command']
        common['pi']['models'] = profile['config']
        require(selection(common)['id'] == ('mistral-5-flash' if key == 'mistral5flash'
                                            else 'gemma-4-31b-it-nvfp4'), 'Wrong model')
        root = QUEUE / key
        summary = run(root, {'revised_plugin': common}, tasks, FROZEN_CA18,
                      arms=('revised_plugin',), availability_budget_s=7200, task_protocol='ca18')
        for c in summary['cases']:
            calls = load(root / c['case_path'] / 'tool-calls.json')
            rows.append(dict(model=key, task=c['task_id'], passed=c['passed'],
                             helper=feature_call_observed(calls, c['task_id']),
                             seconds=c['duration_s'], tools=c['tool_calls'],
                             usage_coverage=c['usage_coverage'], checks=c['checks']))
            require(c['checks']['no_live_case_processes'] and c['checks']['valid_timing']
                    and c['checks']['inputs_unchanged'], 'Development integrity failed')
    require(len(rows) == 4, 'Incomplete development checks')
    gate = all(r['passed'] and r['helper'] for r in rows)
    (QUEUE / 'diagnostics.json').write_text(json.dumps(dict(records=rows, gate_passed=gate,
        breadth_authorized=False, scored=False), indent=2))
    return gate


def launch():
    from evaluation.multimodel.models import ModelUnavailable, check_model
    wait_for_baseline()
    guard()
    require(not NEW.exists(), 'Never reuse a campaign')
    model = load(HERE / 'selection.json')
    status('waiting_for_mistral')
    deadline = time.monotonic() + 24 * 3600
    while True:
        guard()
        try:
            check_model(model['endpoint'], model['id'])
            break
        except ModelUnavailable:
            require(time.monotonic() < deadline, 'Mistral offline for 24 hours')
            time.sleep(120)
    status('freezing')
    command = [sys.executable, str(HERE / 'full_fleet.py')]
    frozen = subprocess.check_output(command + ['--freeze'], cwd=SOURCE, text=True).strip()
    require(frozen == sha(NEW / 'plan.json'), 'Unexpected plan digest')
    compare_plans(load(OLD / 'plan.json'), load(NEW / 'plan.json'))
    private = RUNS / 'ca19-benchmark-config/swarm-spec.3.json'
    require(sha(private) == load(OLD / 'plan.json')['spec_sha256'], 'Spec changed')
    spec = load(private)
    status('checking_pi')
    probe(spec['common'])
    gate = diagnostics(spec)
    # No development expansion. This separately requested same-panel replication
    # measures the unchanged product regardless of preliminary performance.
    guard()
    require(sha(NEW / 'plan.json') == frozen, 'Plan changed during diagnostics')
    subprocess.run([sys.executable, '-m', 'evaluation.remote.job', 'start', '--root', str(JOB),
                    '--name', 'ca19-mistral-full1', '--cwd', str(SOURCE), '--timeout', '86400',
                    '--', *command, '--run', frozen], check=True, cwd=SOURCE)
    status('submitted', plan_sha256=frozen, development_gate_passed=gate)


if __name__ == '__main__':
    os.umask(0o077)
    sys.path.insert(0, str(SOURCE))
    QUEUE.mkdir(exist_ok=False)
    try:
        launch()
    except Exception as exc:
        prior = load(QUEUE / 'status.json') if (QUEUE / 'status.json').exists() else {}
        status('stopped', phase=prior.get('state'), error_type=type(exc).__name__)
        raise
