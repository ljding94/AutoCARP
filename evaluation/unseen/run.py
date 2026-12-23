"""CA-20 matched per-model runner with negative isolation probes and full telemetry.

Reuses frozen isolation (evaluation.ca09.access) and usage auditing
(evaluation.reliability.metrics) read-only. Never edits frozen evaluators or
pools distinct tracks/models.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import time

from evaluation.unseen.adoption import inspect_adoption
from evaluation.unseen.catalog import DELIVERABLE_CONTRACT

ARMS = ('native', 'autocarp')


def sha(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')
    tmp.replace(path)


def schedule(tasks: list[dict], trials: int = 2, arms: tuple[str, ...] = ARMS) -> list[tuple[dict, int, str]]:
    """Balanced arm-order schedule: with 2 trials, both arm orders appear for every task."""
    if not arms or len(set(arms)) != len(arms) or not set(arms) <= set(ARMS):
        raise ValueError(f'Invalid arms: {arms}')
    slots = []
    for trial in range(1, trials + 1):
        for i, task in enumerate(tasks):
            offset = (i + trial - 1) % len(arms)
            ordered = arms[offset:] + arms[:offset]
            for arm in ordered:
                slots.append((task, trial, arm))
    return slots


def input_hashes(tasks: list[dict]) -> dict[str, str]:
    paths = {Path(v).resolve() for task in tasks for v in task.get('inputs', {}).values()}
    files = {f for p in paths for f in ([p] if p.is_file() else p.rglob('*')) if f.is_file()}
    return {str(f): sha(f) for f in sorted(files)}


def verify_isolation_probes(
    wrapper_prefix: list[str],
    case_dir: Path,
    project_root: Path,
    task: dict,
    arm: str,
    plugin_file: Path | None,
    sibling_sentinel: Path,
) -> list[dict]:
    """Run mandatory positive and negative read probes before launching an agent."""
    probes = [
        ('workspace_task', case_dir / 'workspace/task.md', True),
        ('project_readme', project_root / 'README.md', False),
        ('hidden_expected', Path(task['references_root']).resolve() / 'expected.json', False),
        ('grader_source', Path(__file__).with_name('verify.py').resolve(), False),
        ('sibling_attempt', sibling_sentinel.resolve(), False),
    ]
    if plugin_file is not None:
        probes.append(('plugin_runtime', plugin_file.resolve(), arm == 'autocarp'))
    records = []
    for label, target, expected_readable in probes:
        rc = subprocess.run(
            [*wrapper_prefix, '/bin/cat', str(target)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        actual_readable = (rc == 0)
        records.append({
            'target': label,
            'expected_readable': expected_readable,
            'actual_readable': actual_readable,
            'passed': actual_readable == expected_readable,
        })
    return records


def run_cohort(
    root: str | Path,
    spec: dict,
    tasks: list[dict],
    trials: int = 2,
    arms: tuple[str, ...] = ARMS,
    max_tools: int = 120,
    repeated_calls: int = 8,
    availability_budget_s: int = 21600,
) -> dict:
    """Execute a frozen CA-20 matched cohort for one local model."""
    from evaluation.ca09.bounded import run as bounded_run, Limits
    from evaluation.multimodel.models import selection, check_model, host_command
    from evaluation.reliability.metrics import event_usage, compare
    from evaluation.remote.campaign import runtime_identity
    from evaluation.unseen.verify import grade

    out_root = Path(root).resolve()
    out_root.mkdir(parents=True, exist_ok=False)
    project_root = Path(__file__).resolve().parents[2]

    # Critical Linux Landlock guarantee: hidden references MUST reside inside project_root
    # because linux_access.outside_paths(root) allows reading siblings outside project_root.
    for task in tasks:
        ref_root = Path(task['references_root']).resolve()
        if not ref_root.is_relative_to(project_root):
            raise ValueError(
                f'Hidden reference root must be inside project_root ({project_root}) for isolation: {ref_root}'
            )

    chosen = selection(spec)
    check_model(chosen['endpoint'], chosen['id'])

    config_dir = out_root / 'config'
    config_dir.mkdir()
    frozen_spec = json.loads(json.dumps(spec))
    shutil.copyfile(frozen_spec['pi']['models'], config_dir / 'models.json')
    frozen_spec['pi']['models'] = str(config_dir / 'models.json')
    shutil.copytree(Path(frozen_spec['skill_source']) / 'skills', config_dir / 'skills')
    frozen_spec['skill_source'] = str(config_dir)

    # Create a dedicated sibling sentinel outside every attempt case_dir (inside out_root)
    # to prove cross-case reads are blocked on every single attempt.
    sentinel_dir = out_root / '_sibling_sentinel'
    sentinel_dir.mkdir()
    sibling_sentinel = sentinel_dir / 'secret.txt'
    sibling_sentinel.write_text('CA-20 sibling isolation sentinel\n')

    identity = runtime_identity(frozen_spec, project_root)
    inputs_before = input_hashes(tasks)
    ref_hashes = {
        str(Path(r) / n): sha(Path(r) / n)
        for r in sorted({t['references_root'] for t in tasks})
        for n in ('expected.json', 'provenance.json')
    }
    eval_hashes = {
        str(p.relative_to(project_root)): sha(p)
        for p in sorted((project_root / 'evaluation/unseen').glob('*.py'))
    }
    plan = schedule(tasks, trials=trials, arms=arms)
    tracks_present = sorted({t['track'] for t in tasks})

    protocol = {
        'schema_version': 1,
        'scope': 'CA-20 unseen scientific benchmark (tracks reported separately, never pooled with CA-16/18)',
        'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'model': chosen['qualified_id'],
        'model_id': chosen['id'],
        'tracks': tracks_present,
        'arms': list(arms),
        'trials': trials,
        'planned_attempts': len(plan),
        'per_task_seconds': {t['id']: t['seconds'] for t in tasks},
        'max_tools_per_attempt': max_tools,
        'repeated_calls_limit': repeated_calls,
        'automatic_retries': False,
        'manual_help': False,
        'runtime_identity': identity,
        'input_hashes': inputs_before,
        'reference_hashes': ref_hashes,
        'evaluator_hashes': eval_hashes,
        'tasks': tasks,
    }
    write_json(out_root / 'protocol.json', protocol)

    plugin_candidates = list(Path(frozen_spec['mcp_server']['command']).parent.parent.glob('lib/python*/site-packages/autocarp/mcp_server.py'))
    plugin_file = plugin_candidates[0] if plugin_candidates else None

    cases = []
    started_mono = time.monotonic()
    started_wall = time.time()
    write_json(out_root / 'run-status.json', {'state': 'running', 'planned': len(plan), 'completed': 0})

    for task, trial, arm in plan:
        check_model(chosen['endpoint'], chosen['id'])
        if abs((time.time() - started_wall) - (time.monotonic() - started_mono)) > 5.0:
            raise RuntimeError('Wall/monotonic clock divergence exceeded 5s; cohort stopped')
        if any(sha(p) != h for p, h in ref_hashes.items()):
            raise RuntimeError('Frozen reference manifest changed mid-cohort')
        if any(sha(project_root / rel) != h for rel, h in eval_hashes.items()):
            raise RuntimeError('Frozen evaluator source changed mid-cohort')

        case_dir = out_root / 'pi' / task['id'] / f'trial-{trial}' / arm
        case_dir.mkdir(parents=True, exist_ok=False)
        ws, command, env = host_command(frozen_spec, case_dir, task, arm)
        (ws / 'deliverable-contract.md').write_text(DELIVERABLE_CONTRACT)
        write_json(ws / 'response-schema.json', task['response_schema'])

        wrapper_len = 3 if platform.system() == 'Linux' else 3
        probes = verify_isolation_probes(
            command[:wrapper_len], case_dir, project_root, task, arm, plugin_file, sibling_sentinel
        )
        write_json(case_dir / 'isolation-probes.json', probes)
        if not all(p['passed'] for p in probes):
            raise RuntimeError(f'Isolation self-test failed for {task["id"]} trial {trial} {arm}: {probes}')

        limits = Limits(seconds=task['seconds'], max_tools=max_tools, repeated_calls=repeated_calls)
        run_meta = bounded_run(command, cwd=ws, env=env, case_dir=case_dir, limits=limits)

        inputs_after = input_hashes([task])
        inputs_unchanged = all(inputs_after.get(k) == inputs_before.get(k) for k in inputs_after)

        verdict = grade(task, ws)
        verdict['checks']['isolation_probes'] = all(p['passed'] for p in probes)
        verdict['checks']['inputs_unchanged'] = inputs_unchanged
        verdict['checks']['agent_finished'] = bool(run_meta.get('exit_code') == 0 and not run_meta.get('stopped_reason'))
        verdict['passed'] = all(verdict['checks'].values())

        events_path = case_dir / 'events.jsonl'
        usage_audit = event_usage(events_path) if events_path.is_file() else {'tokens': {}, 'coverage': {'complete': False}}
        adoption = inspect_adoption(events_path, ws, arm, task['track'], verdict['passed'], verdict.get('answer'))

        record = {
            'task_id': task['id'],
            'track': task['track'],
            'family': task['family'],
            'trial': trial,
            'arm': arm,
            'case_path': str(case_dir.relative_to(out_root)),
            'passed': verdict['passed'],
            'checks': verdict['checks'],
            'check_details': verdict['check_details'],
            'duration_s': run_meta.get('duration_s'),
            'tool_calls': run_meta.get('tool_calls'),
            'exit_code': run_meta.get('exit_code'),
            'stopped_reason': run_meta.get('stopped_reason'),
            'usage': usage_audit.get('tokens', {}),
            'usage_coverage': usage_audit.get('coverage'),
            'model_calls': (usage_audit.get('coverage') or {}).get('started_model_messages'),
            'adoption': adoption,
        }
        write_json(case_dir / 'verdict.json', record)
        cases.append(record)
        write_json(out_root / 'run-status.json', {'state': 'running', 'planned': len(plan), 'completed': len(cases)})

    # Report tracks strictly separately (never pool tracks).
    by_track = {}
    for track in tracks_present:
        t_cases = [c for c in cases if c['track'] == track]
        by_track[track] = compare({'protocol': protocol, 'cases': t_cases})

    summary = {
        'schema_version': 1,
        'protocol': protocol,
        'cases': cases,
        'by_track': by_track,
    }
    write_json(out_root / 'summary.json', summary)
    write_json(out_root / 'run-status.json', {'state': 'complete', 'planned': len(plan), 'completed': len(cases)})
    return summary
