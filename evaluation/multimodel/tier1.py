"""CA-19 standalone Spark launch for the frozen C3 local fleet comparison."""
import argparse
from copy import deepcopy
import os
from pathlib import Path
import sys


BASE = Path('/home/ldq/Work/AutoCARP')
SOURCE = BASE / 'campaigns/ca19-swarm-evaluator1'
PARENT = BASE / 'runs/ca19-swarm-loop.1'
MODELS = {
    'gemma': 'gemma-local/gemma-4-31b-it-nvfp4',
    'glimmer': 'glimmer-local/glimmer-1.5-30b',
    'nemotron': 'nemotron-local/nemotron-3.5-super-vl-120b-nvfp4',
}
REFERENCE = BASE / 'runs/ca19-fleet-full.1/plan.json'
REFERENCE_SHA = 'a9410d7bde87faf64c80efb0afb46cdd07a983ced4529b5d124d36e8693bc0ac'


def check_reference(plan, reference):
    varying = {'model', 'model_sha256', 'runner_sha256'}
    if set(plan) != set(reference) or any(plan[k] != reference[k] for k in reference.keys() - varying):
        raise ValueError('Tier 1 protocol changed')


def root_for(key):
    return BASE / 'runs' / f'ca19-tier1-{key}.1'


def queue(hashes):
    from evaluation.multimodel.iteration import load, run_process, save_new, sha
    directory = BASE / 'runs/ca19-tier1-queue.1'
    jobs = dict(zip(MODELS, hashes, strict=True))
    for key, expected in jobs.items():
        root = root_for(key)
        if sha(root / 'plan.json') != expected or (root / 'started.json').exists():
            raise ValueError('Missing, changed or used plan')
    directory.mkdir(exist_ok=False)
    save_new(directory / 'sequence.json', jobs)
    for key, expected in jobs.items():
        if (directory / 'STOP').exists():
            raise RuntimeError('Queue stopped')
        command = [sys.executable, str(Path(__file__).resolve()), '--key', key, '--run', expected]
        if run_process(command, directory / (key + '.log'), 86400):
            raise RuntimeError('Review incomplete cohort before continuing')
        root = root_for(key)
        receipt = load(root / 'complete.json')
        if receipt != dict(plan_sha256=expected, attempts=108,
                           summary_sha256=sha(root / 'cohort/summary.json')):
            raise ValueError('Invalid completion receipt')
    save_new(directory / 'complete.json', jobs)


ARMS = ('native', 'revised_plugin')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--freeze', action='store_true')
    mode.add_argument('--run', metavar='PLAN_SHA256')
    mode.add_argument('--queue', nargs=3, metavar=('GEMMA', 'GLIMMER', 'NEMOTRON'))
    parser.add_argument('--key', choices=MODELS)
    args = parser.parse_args()
    if bool(args.key) == bool(args.queue):
        parser.error('Supply --key for a single model only')
    os.umask(0o077)
    sys.path.insert(0, str(SOURCE))
    from evaluation.multimodel.iteration import (
        all_tasks, checked_candidate, checked_plan, data_seal, digest, load, save_new, sha,
    )
    from evaluation.multimodel.models import check_model, selection
    from evaluation.multimodel.original import FROZEN_SUMMARY
    from evaluation.multimodel.run import run, schedule

    for name in ('iteration', 'run', 'original', 'models'):
        path = Path(sys.modules['evaluation.multimodel.' + name].__file__)
        if not path.resolve().is_relative_to(SOURCE):
            raise ValueError('Expected frozen evaluator imports')
    if args.queue:
        return queue(args.queue)
    root = root_for(args.key)
    if sha(PARENT / 'plan.json') != 'b234ed51fe0504e8bfb06f6924d0d835fb7320164ff4af5f9c44c03cfa29ac77':
        raise ValueError('Parent plan changed')
    parent, _ = checked_plan(PARENT)
    record, spec = checked_candidate(PARENT, '03', parent)
    if sha(PARENT / 'candidates/03/candidate.json') != 'ac7f3ae849c874d1640289c2bd690f6e1384c394114c86f847bca204e89ac612':
        raise ValueError('Frozen candidate changed')
    tasks = all_tasks(parent['summary_path'])
    candidate = spec['variants']['revised_plugin']
    if (BASE / 'runs/ca19-full-ergo.1/queue-status.json').exists():
        if load(BASE / 'runs/ca19-full-ergo.1/queue-status.json')['state'] != 'cancelled':
            raise RuntimeError('Waiting Ergo job must be withdrawn first')
    # Frozen GPT-OSS payloads stay in their original campaign directories.
    folder = Path(__file__).resolve().parent / args.key
    profile = dict(config=str(folder / 'models.json'), selection=load(folder / 'selection.json'))
    common = deepcopy(spec['common'])
    common.update(source_commit=candidate['source_commit'], wheel=candidate['wheel'],
                  skill_source=candidate['skill_source'], model_selection=profile['selection'])
    common['mcp_server']['command'] = candidate['command']
    common['pi']['models'] = profile['config']
    model = selection(common)
    probe = load(folder / 'probe.json')
    if (model['qualified_id'] != MODELS[args.key] or probe['model'] != model['qualified_id']
            or probe['config_sha256'] != sha(folder / 'models.json')
            or probe['selection_sha256'] != sha(folder / 'selection.json')
            or probe['exit_code'] != 0 or not all(probe[k] is True for k in ('read', 'completed', 'receipt'))):
        raise ValueError('Expected a verified local Pi profile')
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
    if sha(REFERENCE) != REFERENCE_SHA:
        raise ValueError('Reference plan changed')
    check_reference(plan, load(REFERENCE))
    manifest = root / 'plan.json'
    if args.freeze:
        check_model(model["endpoint"], model["id"])
        root.mkdir(exist_ok=False)
        save_new(manifest, plan)
        print(sha(manifest))
        return
    if sha(manifest) != args.run or plan != load(manifest):
        raise ValueError('Plan digest or configuration changed')
    if (root / 'STOP').exists():
        raise RuntimeError('Launch cancelled')
    save_new(root / 'started.json', {'plan_sha256': args.run})
    result = run(root / 'cohort', {arm: deepcopy(common) for arm in ARMS}, tasks,
                 FROZEN_SUMMARY, trials=3, arms=ARMS,
                 availability_budget_s=plan['outage_budget_s'], task_protocol='ca16')
    observed = [(c['task_id'], c['trial'], c['arm']) for c in result['cases']]
    if observed != slots or digest(data_seal(tasks)) != plan['data_sha256']:
        raise ValueError('Incomplete schedule or changed input evidence')
    save_new(root / 'complete.json', dict(plan_sha256=args.run, attempts=len(slots),
             summary_sha256=sha(root / 'cohort/summary.json')))


if __name__ == '__main__':
    main()
