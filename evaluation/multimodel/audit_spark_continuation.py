"""Read-only December 25 CA-19 audit. Run from the Spark runs directory."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import statistics
import subprocess

FIRST = 'fff3aca6e618d55586f36a7615d92d5dee4b0287c8288c6f1e91dbe568380af5'
SECOND = '995df1bd93f4087c2eddcf1319d86048857047cd5a215ef0e5d2a5c1ae1f3807'


def check(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return path.read_bytes()


def sha(path):
    return hashlib.sha256(read(path)).hexdigest()


def load(path):
    return json.loads(read(path))


def digest(keys):
    return hashlib.sha256(json.dumps(keys, sort_keys=True).encode()).hexdigest()


def metrics(rows):
    return dict(passed=sum(r['passed'] for r in rows), attempts=len(rows),
                adoption=sum(r['plugin_adoption'] for r in rows),
                timeouts=sum(r['termination']['stop_reason'] == 'time_limit' for r in rows),
                median_s=statistics.median(r['duration_s'] for r in rows),
                tools=sum(r['tool_calls'] for r in rows),
                complete_usage_cases=sum(r['usage_coverage']['complete'] for r in rows),
                usage_messages={k: sum(r['usage_coverage'][k] for r in rows)
                                for k in ('started_model_messages', 'complete_usage_messages')},
                observed_tokens={k: sum(r['usage'].get(k) or 0 for r in rows)
                                 for k in ('input', 'output', 'cacheRead', 'cacheWrite')})


def audit():
    first, second = [Path(f'ca19-tier1-spark-nemotron.{i}') for i in (1, 2)]
    job = load(Path('ca19-tier1-spark-job.2/status.json'))
    status = load(second/'cohort/run-status.json')
    check(sha(first/'plan.json') == FIRST and sha(second/'plan.json') == SECOND, 'plans')
    plan, continuation = [load(d/'plan.json') for d in (first, second)]
    check(sha(first/'cohort/summary.json') == continuation['prefix_sha256'], 'prefix')
    check(load(second/'started.json') == continuation, 'start seal')
    check(sha(Path('ca19-tier1-spark-payload.1/continue_spark.py')) == continuation['runner_sha256'], 'runner')
    if job['state'] == 'running':
        birth = subprocess.check_output(['ps', '-p', str(job['pid']), '-o', 'lstart='], text=True)
        check(birth.strip() == job['birth'], 'process changed')
        return dict(state='running', preserved=36, continuation=status)
    check(job.get('exit_code') == 0 and (second/'complete.json').exists(), str((job['state'], status)))
    receipt = load(second/'complete.json')
    check(receipt == dict(prefix_sha256=continuation['prefix_sha256'], plan_sha256=SECOND,
                          summary_sha256=sha(second/'cohort/summary.json'), attempts=108), 'receipt')
    rows = []
    artifacts = []
    for root, count in ((first, 36), (second, 72)):
        cohort = root/'cohort'
        cases = load(cohort/'summary.json')['cases']
        check(len(cases) == count, 'segment length')
        for r in cases:
            folder = cohort/r['case_path']
            check(r['model'] == plan['model'], 'model')
            check(load(folder/'verification.json') == r and sha(folder/'events.jsonl') == r['events_sha256'], str(folder))
            cleanup = load(folder/'cleanup.json')
            check(cleanup['passed'] and not cleanup['remaining'], 'cleanup')
            files = [str(p) for p in (folder/'workspace').rglob('*')
                     if p.suffix in {'.igb', '.png', '.csv', '.pdf', '.sv'} and p.is_file()]
            artifacts.append(dict(case=str(folder), passed=r['passed'], files=sorted(files)))
        rows.extend(cases)
    keys = [(r['task_id'], r['trial'], r['arm']) for r in rows]
    check(len(set(keys)) == 108 and digest(keys) == plan['schedule_sha256']
          and digest(keys[36:]) == continuation['remaining_schedule_sha256'], 'schedule')
    pairs = Counter()
    for task in plan['task_sha256']:
        for trial in range(1, 4):
            wins = [r['arm'] for r in rows if r['task_id'] == task and r['trial'] == trial and r['passed']]
            pairs['both' if len(wins) == 2 else wins[0] if wins else 'neither'] += 1
    check(sum(pairs.values()) == 54, 'pairs')
    return dict(state='verified', receipt=receipt, pairs=pairs, artifacts=artifacts,
                caveats=['Interrupted after trial 1', 'Brief CA-20 work overlapped slot 37'],
                arms={a: metrics([r for r in rows if r['arm'] == a]) for a in plan['arms']})


if __name__ == '__main__':
    print(json.dumps(audit()))
