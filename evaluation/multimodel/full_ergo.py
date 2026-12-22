"""CA-19 standalone Spark launch for the frozen C3 full Ergo comparison."""
import argparse
from copy import deepcopy
import os
from pathlib import Path
import sys
import subprocess
import time

BASE = Path('/home/ldq/Work/AutoCARP')
SOURCE = BASE / 'campaigns/ca19-swarm-evaluator1'
PARENT = BASE / 'runs/ca19-swarm-loop.1'
ROOT = BASE / 'runs/ca19-full-ergo.1'
ARMS = ('native', 'revised_plugin')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--freeze', action='store_true')
    mode.add_argument('--run', metavar='PLAN_SHA256')
    mode.add_argument('--queue', metavar='PLAN_SHA256')
    args = parser.parse_args()
    os.umask(0o077)
    sys.path.insert(0, str(SOURCE))
    from evaluation.multimodel.iteration import (
        all_tasks, checked_candidate, checked_plan, data_seal, digest, load, save_new, sha,
    )
    from evaluation.multimodel.models import ModelUnavailable, check_model, selection
    from evaluation.multimodel.original import FROZEN_SUMMARY
    from evaluation.multimodel.run import run, schedule

    for name in ('iteration', 'run', 'original', 'models'):
        path = Path(sys.modules['evaluation.multimodel.' + name].__file__)
        if not path.resolve().is_relative_to(SOURCE):
            raise ValueError('Expected frozen evaluator imports')
    if sha(PARENT / 'plan.json') != 'b234ed51fe0504e8bfb06f6924d0d835fb7320164ff4af5f9c44c03cfa29ac77':
        raise ValueError('Parent plan changed')
    parent, _ = checked_plan(PARENT)
    record, spec = checked_candidate(PARENT, '03', parent)
    if sha(PARENT / 'candidates/03/candidate.json') != 'ac7f3ae849c874d1640289c2bd690f6e1384c394114c86f847bca204e89ac612':
        raise ValueError('Frozen candidate changed')
    tasks = all_tasks(parent['summary_path'])
    candidate = spec['variants']['revised_plugin']
    profile = next(p for p in spec['model_profiles'] if p['key'] == 'ergo')
    common = deepcopy(spec['common'])
    common.update(source_commit=candidate['source_commit'], wheel=candidate['wheel'],
                  skill_source=candidate['skill_source'], model_selection=profile['selection'])
    common['mcp_server']['command'] = candidate['command']
    common['pi']['models'] = profile['config']
    model = selection(common)
    if model['qualified_id'] != 'ergo-local/ergo':
        raise ValueError('Expected local Ergo')
    slots = [(t['id'], trial, arm) for t, trial, arm in schedule(tasks, 3, ARMS)]
    if len(slots) != 108 or len(set(slots)) != 108:
        raise ValueError('Expected 18 unique tasks with three matched trials')
    plan = dict(scope='Full original CA-16 known-task comparison on a configured host',
                model=model['qualified_id'], model_sha256=sha(profile['config']),
                candidate_commit=candidate['source_commit'], wheel_sha256=sha(candidate['wheel']),
                spec_sha256=record['spec_sha256'], evaluator_commit=parent['evaluator']['commit'],
                runner_sha256=sha(Path(__file__)), original_summary_sha256=FROZEN_SUMMARY,
                data_sha256=digest(data_seal(tasks)), grader_sha256=digest(parent['graders']),
                task_sha256={t['id']: digest(t) for t in tasks},
                task_seconds={t['id']: t['seconds'] for t in tasks},
                arms=list(ARMS), trials=3, tools=120, repeated_calls=8, planned_attempts=108,
                schedule_sha256=digest(slots), max_wall_s=86400, outage_budget_s=7200,
                automatic_retries=False, development_gate_passed=False)
    manifest = ROOT / 'plan.json'
    if args.freeze:
        ROOT.mkdir(exist_ok=False)
        save_new(manifest, plan)
        print(sha(manifest))
        return
    if sha(manifest) != (args.queue or args.run) or plan != load(manifest):
        raise ValueError('Plan digest or configuration changed')
    if args.queue:
        from evaluation.expanded.run import write
        deadline = time.monotonic() + 48 * 3600
        save_new(ROOT / 'queued.json', dict(plan_sha256=args.queue, queued_unix=time.time()))
        while time.monotonic() < deadline:
            if (ROOT / 'STOP').exists():
                write(ROOT / 'queue-status.json', dict(state='cancelled'))
                return
            try:
                check_model(model['endpoint'], model['id'])
            except ModelUnavailable:
                write(ROOT / 'queue-status.json', dict(state='waiting_for_ergo', checked_unix=time.time()))
                time.sleep(120)
                continue
            if sha(Path(__file__)) != plan['runner_sha256'] or (ROOT / 'STOP').exists():
                raise RuntimeError('Launch cancelled or runner changed')
            subprocess.run([sys.executable, '-m', 'evaluation.remote.job', 'start',
                            '--root', str(BASE / 'runs/ca19-full-ergo-job.1'),
                            '--name', 'ca19-full-ergo1', '--cwd', str(SOURCE),
                            '--timeout', str(plan['max_wall_s']), '--', sys.executable,
                            str(Path(__file__).resolve()), '--run', args.queue],
                           cwd=SOURCE, check=True)
            write(ROOT / 'queue-status.json', dict(state='submitted', submitted_unix=time.time()))
            return
        write(ROOT / 'queue-status.json', dict(state='expired'))
        raise RuntimeError('Ergo did not become available in 48 hours')
    if (ROOT / 'STOP').exists():
        raise RuntimeError('Launch cancelled')
    save_new(ROOT / 'started.json', {'plan_sha256': args.run})
    result = run(ROOT / 'cohort', {arm: deepcopy(common) for arm in ARMS}, tasks,
                 FROZEN_SUMMARY, trials=3, arms=ARMS,
                 availability_budget_s=plan['outage_budget_s'], task_protocol='ca16')
    observed = [(c['task_id'], c['trial'], c['arm']) for c in result['cases']]
    if observed != slots or digest(data_seal(tasks)) != plan['data_sha256']:
        raise ValueError('Incomplete schedule or changed input evidence')
    save_new(ROOT / 'complete.json', dict(plan_sha256=args.run, attempts=len(slots),
             summary_sha256=sha(ROOT / 'cohort/summary.json')))


if __name__ == '__main__':
    main()
