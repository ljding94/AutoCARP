"""CA-20 matched per-model runner with negative isolation probes and full telemetry.

Reuses frozen isolation (evaluation.ca09.access), bounded execution
(evaluation.ca09.bounded), and usage auditing (evaluation.reliability.metrics)
read-only. Never edits frozen evaluators or pools distinct tracks/models.
"""
from __future__ import annotations

from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import shutil
import time

from evaluation.unseen.adoption import inspect_adoption
from evaluation.unseen.catalog import DELIVERABLE_CONTRACT

ARMS = ('native', 'autocarp')
TOKEN_KEYS = ('input', 'output', 'cacheRead', 'cacheWrite')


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
    """Snapshot exact file manifest for declared task inputs, preserving missing paths explicitly."""
    manifest: dict[str, str] = {}
    for task in tasks:
        for raw_path in task.get('inputs', {}).values():
            p = Path(raw_path).resolve()
            if p.is_file():
                manifest[str(p)] = sha(p)
            elif p.is_dir():
                for child in sorted(p.rglob('*')):
                    if child.is_file():
                        manifest[str(child)] = sha(child)
            else:
                manifest[str(p)] = '<MISSING>'
    return dict(sorted(manifest.items()))


def resolve_isolation_root(spec: dict, repo_root: Path) -> Path:
    """Match evaluation.ca09.benchmark's project-root isolation semantics (including worktrees)."""
    if spec.get('isolation_root'):
        return Path(spec['isolation_root']).resolve()
    root = repo_root.resolve()
    if '.worktrees' in root.parts:
        root = root.parents[1]
    return root


def resolve_plugin_probe_file(spec: dict) -> Path:
    """Locate an existing file inside the installed plugin runtime for both-arm isolation probes."""
    explicit = spec.get('plugin_probe_file')
    if explicit:
        probe = Path(explicit).resolve()
        if not probe.is_file():
            raise FileNotFoundError(f'Declared plugin_probe_file does not exist: {probe}')
        return probe
    cmd = Path(spec['mcp_server']['command'])
    runtime_root = cmd.parent.parent
    candidates = sorted(runtime_root.glob('lib/python*/site-packages/autocarp/mcp_server.py'))
    if candidates and candidates[0].is_file():
        return candidates[0].resolve()
    if cmd.is_file():
        return cmd.resolve()
    raise FileNotFoundError(f'Cannot locate existing plugin runtime probe file under {runtime_root}')


def verify_isolation_probes(
    wrapper_prefix: list[str],
    case_dir: Path,
    project_root: Path,
    task: dict,
    arm: str,
    plugin_file: Path,
    sibling_sentinel: Path,
) -> list[dict]:
    """Run mandatory positive and negative read probes before launching an agent.

    Every target must exist on disk prior to probing so a missing path can never
    falsely satisfy a negative read test. The plugin runtime target is required
    for both arms (readable only on autocarp, denied on native).
    """
    if plugin_file is None:
        raise ValueError('Plugin runtime probe target is required for both arms')
    probes = [
        ('workspace_task', (case_dir / 'workspace/task.md').resolve(), True),
        ('project_readme', (project_root / 'README.md').resolve(), False),
        ('hidden_expected', (Path(task['references_root']).resolve() / 'expected.json').resolve(), False),
        ('grader_source', Path(__file__).with_name('verify.py').resolve(), False),
        ('sibling_attempt', Path(sibling_sentinel).resolve(), False),
        ('plugin_runtime', Path(plugin_file).resolve(), arm == 'autocarp'),
    ]
    from evaluation.unseen.probes import verify
    return verify(wrapper_prefix, probes)


def _usage_from_audit(events_path: Path, event_usage_fn) -> tuple[dict, dict, str | None]:
    """Audit raw Pi event usage without imputing zeros for incomplete or missing records."""
    if not events_path.is_file():
        empty_cov = {
            'started_model_messages': 0,
            'ended_model_messages': 0,
            'complete_usage_messages': 0,
            'missing_field_messages': 0,
            'complete': False,
        }
        return {k: None for k in TOKEN_KEYS} | {'reasoning': None}, empty_cov, None
    audit = event_usage_fn(events_path)
    cov = audit['coverage']
    if cov.get('complete') is True:
        usage = {**audit['tokens'], 'reasoning': audit['reasoning_tokens']}
    else:
        # Preserve missing usage: do not pass partial zero-initialized sums as complete totals.
        usage = {k: None for k in TOKEN_KEYS} | {'reasoning': None}
    return usage, cov, audit.get('events_sha256')


def run_cohort(
    root: str | Path,
    spec: dict,
    tasks: list[dict],
    trials: int = 2,
    arms: tuple[str, ...] = ARMS,
    max_tools: int = 120,
    repeated_calls: int = 8,
    availability_budget_s: int = 21600,
    check_availability: bool = True,
    slot_trial: int | None = None,
) -> dict:
    """Execute a frozen CA-20 matched cohort for one local model."""
    from evaluation.ca09.benchmark import events
    from evaluation.ca09.bounded import run as bounded_run, Limits, artifact_version
    from evaluation.multimodel.models import selection, check_model, host_command
    from evaluation.reliability.metrics import event_usage, compare
    from evaluation.remote.campaign import runtime_identity
    from evaluation.unseen.verify import grade

    if check_availability and spec.get('strict_isolation') is not True:
        raise ValueError('Live Pi requires the strict Linux execution boundary')
    out_root = Path(root).resolve()
    out_root.mkdir(parents=True, exist_ok=False)
    repo_root = Path(__file__).resolve().parents[2]
    isolation_root = resolve_isolation_root(spec, repo_root)

    # Critical Linux Landlock & macOS sandbox-exec guarantee: hidden references MUST reside
    # inside isolation_root so outside_paths() never exposes expected.json.
    for task in tasks:
        ref_root = Path(task['references_root']).resolve()
        if not ref_root.is_relative_to(isolation_root):
            raise ValueError(
                f'Hidden reference root must be inside isolation_root ({isolation_root}): {ref_root}'
            )

    chosen = selection(spec)
    if check_availability:
        check_model(chosen['endpoint'], chosen['id'])

    config_dir = out_root / 'config'
    config_dir.mkdir()
    frozen_spec = json.loads(json.dumps(spec))
    shutil.copyfile(frozen_spec['pi']['models'], config_dir / 'models.json')
    frozen_spec['pi']['models'] = str(config_dir / 'models.json')
    shutil.copytree(Path(frozen_spec['skill_source']) / 'skills', config_dir / 'skills')
    frozen_spec['skill_source'] = str(config_dir)

    # Dedicated sibling sentinel outside every case_dir (inside out_root) to prove
    # cross-case reads are blocked on every single attempt.
    sentinel_dir = out_root / '_sibling_sentinel'
    sentinel_dir.mkdir()
    sibling_sentinel = sentinel_dir / 'secret.txt'
    sibling_sentinel.write_text('CA-20 sibling isolation sentinel\n')

    plugin_file = resolve_plugin_probe_file(frozen_spec)
    identity = runtime_identity(frozen_spec, repo_root)
    inputs_before = input_hashes(tasks)
    if any(v == '<MISSING>' for v in inputs_before.values()):
        missing = [k for k, v in inputs_before.items() if v == '<MISSING>']
        raise FileNotFoundError(f'Missing declared task input(s) before cohort start: {missing}')

    ref_hashes = {
        str(Path(r) / n): sha(Path(r) / n)
        for r in sorted({t['references_root'] for t in tasks})
        for n in ('expected.json', 'provenance.json')
    }
    eval_hashes = {
        str(p.relative_to(repo_root)): sha(p)
        for p in sorted((repo_root / 'evaluation/unseen').glob('*.py'))
    }
    plan = schedule(tasks, trials=trials, arms=arms)
    if slot_trial is not None:
        if slot_trial not in (1, 2) or len(plan) != 1 or not spec.get('strict_isolation'):
            raise ValueError('Single-slot execution requires the strict launcher')
        plan = [(tasks[0], slot_trial, arms[0])]
    tracks_present = sorted({t['track'] for t in tasks})
    track_planned = {
        track: sum(1 for t in tasks if t['track'] == track) * trials * len(arms)
        for track in tracks_present
    }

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
        'track_planned_attempts': track_planned,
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

    cases: list[dict] = []
    started_mono = time.monotonic()
    started_wall = time.time()

    def write_status(state: str, **extra) -> None:
        write_json(out_root / 'run-status.json', {
            'state': state,
            'planned': len(plan),
            'completed': len(cases),
            'model': chosen['id'],
            **extra,
        })

    def build_by_track() -> dict:
        out = {}
        for track in tracks_present:
            t_cases = [c for c in cases if c['track'] == track]
            t_protocol = {**protocol, 'track': track, 'planned_attempts': track_planned[track]}
            out[track] = compare({'protocol': t_protocol, 'cases': t_cases})
        return out

    write_status('running')
    try:
        for task, trial, arm in plan:
            if check_availability:
                check_model(chosen['endpoint'], chosen['id'])
            if abs((time.time() - started_wall) - (time.monotonic() - started_mono)) > 5.0:
                raise RuntimeError('Wall/monotonic clock divergence exceeded 5s; cohort stopped')
            if any(sha(p) != h for p, h in ref_hashes.items()):
                raise RuntimeError('Frozen reference manifest changed mid-cohort')
            if any(sha(repo_root / rel) != h for rel, h in eval_hashes.items()):
                raise RuntimeError('Frozen evaluator source changed mid-cohort')

            task_inputs_before = input_hashes([task])
            case_dir = out_root / 'pi' / task['id'] / f'trial-{trial}' / arm
            case_dir.mkdir(parents=True, exist_ok=False)
            write_status('running', task_id=task['id'], trial=trial, arm=arm)

            ws, command, env = host_command(frozen_spec, case_dir, task, arm)
            (ws / 'deliverable-contract.md').write_text(DELIVERABLE_CONTRACT)
            write_json(ws / 'response-schema.json', task['response_schema'])

            strict = frozen_spec.get('strict_isolation', False)
            if strict:
                from evaluation.unseen.isolate import isolated
                boundary = isolated(frozen_spec, case_dir, task, arm, plugin_file,
                                    sibling_sentinel, chosen, command, env)
            else:
                probes = verify_isolation_probes(
                    command[:3], case_dir, isolation_root, task, arm, plugin_file, sibling_sentinel
                )
                boundary = nullcontext((command, env, probes))
            with boundary as (command, env, probes):
                write_json(case_dir / 'isolation-probes.json', probes)
                if not all(p['passed'] for p in probes):
                    raise RuntimeError(f'Isolation self-test failed for {task["id"]} trial {trial} {arm}: {probes}')

                events_path = case_dir / 'events.jsonl'
                stderr_path = case_dir / 'stderr.log'
                limits = Limits(seconds=task['seconds'], tools=max_tools, repeated_calls=repeated_calls)
                case_wall0 = time.time()
                case_mono0 = time.monotonic()
                term = bounded_run(
                    command,
                    ws,
                    env,
                    events_path,
                    stderr_path,
                    limits,
                    ready=lambda: False,
                    progress=lambda: artifact_version(ws),
                )
                elapsed_wall = time.time() - case_wall0
                elapsed_mono = time.monotonic() - case_mono0
            if strict:
                from evaluation.reliability.cleanup import cleanup
                clean = cleanup(case_dir)
                write_json(case_dir / 'cleanup.json', clean)
                if not clean['passed'] or clean['remaining']:
                    raise RuntimeError('Case processes still running')
            stop_reason = term['stop_reason']
            exit_code = 124 if stop_reason == 'time_limit' else term['exit_code']
            clock_gap = stop_reason == 'clock_gap' or abs(elapsed_wall - elapsed_mono) > 5.0
            timing = {
                'exit_code': exit_code,
                'actual_process_exit_code': term['exit_code'],
                'stop_reason': stop_reason,
                'duration_wall_s': elapsed_wall,
                'duration_monotonic_s': elapsed_mono,
                'clock_gap_s': elapsed_wall - elapsed_mono,
                'suspension_or_clock_jump': clock_gap,
            }
            write_json(case_dir / 'timing.json', timing)

            calls, _, parsed = events('pi', events_path) if events_path.is_file() else ([], {}, {'completed': False, 'final_message': ''})
            write_json(case_dir / 'answer-and-trace.json', {
                'final_message': parsed.get('final_message', ''),
                'completed': bool(parsed.get('completed')),
            })
            usage, usage_cov, events_sha = _usage_from_audit(events_path, event_usage)

            # Exact pre/post per-task input manifest comparison (detects modifications and deletions).
            task_inputs_after = input_hashes([task])
            inputs_unchanged = (task_inputs_after == task_inputs_before)

            verdict = grade(task, ws)
            verdict['checks']['isolation_probes'] = all(p['passed'] for p in probes)
            verdict['checks']['inputs_unchanged'] = inputs_unchanged
            verdict['checks']['valid_timing'] = not clock_gap
            verdict['checks']['agent_finished'] = bool(
                stop_reason == 'process_exit' and exit_code == 0 and parsed.get('completed')
            )
            verdict['passed'] = all(verdict['checks'].values())

            if verdict['passed']:
                failure_class = 'accepted'
            elif stop_reason == 'time_limit' or exit_code == 124:
                failure_class = 'timed_out'
            elif stop_reason in ('tool_limit', 'repeated_call_without_artifact_progress', 'clock_gap'):
                failure_class = stop_reason
            elif not verdict['checks']['agent_finished']:
                failure_class = 'agent_incomplete'
            else:
                failure_class = 'scientific_or_deliverable_mismatch'

            adoption = inspect_adoption(events_path, ws, arm, task['track'], verdict['passed'], verdict.get('answer'))

            record = {
                'task_id': task['id'],
                'track': task['track'],
                'family': task['family'],
                'trial': trial,
                'arm': arm,
                'case_path': str(case_dir.relative_to(out_root)),
                'passed': verdict['passed'],
                'failure_class': failure_class,
                'raw': verdict.get('raw'),
                'human_scientific_visual_review': 'pending',
                'checks': verdict['checks'],
                'check_details': verdict['check_details'],
                'duration_s': term['duration_s'],
                'tool_calls': term['tool_calls_observed'],
                'tool_calls_parsed': len(calls),
                'exit_code': exit_code,
                'actual_process_exit_code': term['exit_code'],
                'stop_reason': stop_reason,
                'termination': term,
                'timing': timing,
                'usage': usage,
                'usage_coverage': usage_cov,
                'model_calls': usage_cov.get('started_model_messages'),
                'events_sha256': events_sha,
                'adoption': adoption,
            }
            write_json(case_dir / 'verdict.json', record)
            cases.append(record)
            write_json(out_root / 'summary.json', {
                'schema_version': 1, 'protocol': protocol, 'cases': cases, 'by_track': build_by_track(),
            })
            if strict and (clean['case_processes_alive_at_agent_exit'] or not inputs_unchanged
                           or not usage_cov.get('started_model_messages')):
                raise RuntimeError('Review case cleanup, input integrity or missing model traffic')
            if clock_gap:
                raise RuntimeError(f'Case timing invalid (clock gap) on {task["id"]} trial {trial} {arm}')

        final_inputs = input_hashes(tasks)
        all_inputs_ok = (final_inputs == inputs_before)
        write_json(out_root / 'input-integrity.json', {
            'passed': all_inputs_ok,
            'before': inputs_before,
            'after': final_inputs,
        })
        if not all_inputs_ok:
            raise RuntimeError('Final input integrity check failed: inputs changed or were deleted')

        summary = {
            'schema_version': 1,
            'protocol': protocol,
            'cases': cases,
            'by_track': build_by_track(),
        }
        write_json(out_root / 'summary.json', summary)
        write_status('complete_awaiting_review')
        return summary
    except Exception as err:
        if frozen_spec.get('strict_isolation') and 'case_dir' in locals():
            from evaluation.reliability.cleanup import cleanup
            write_json(case_dir / 'blocked.json', {
                'type': type(err).__name__, 'error': str(err)[:500],
                'cleanup': cleanup(case_dir),
            })
        partial = {
            'schema_version': 1,
            'protocol': protocol,
            'cases': cases,
            'by_track': build_by_track(),
        }
        write_json(out_root / 'summary.json', partial)
        write_status('infrastructure_blocked', error=f'{type(err).__name__}: {str(err)[:500]}')
        raise
